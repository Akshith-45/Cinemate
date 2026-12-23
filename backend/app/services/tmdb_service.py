"""TMDB API HTTP client and cache-aside service layer."""

from __future__ import annotations

import copy
import logging
import threading
import time
from typing import Any
from urllib.parse import urlencode

import requests
from flask import current_app

from app.models.movie_cache_model import get_cached_response, upsert_cache_entry
from app.utils.release_eligibility import filter_upcoming_items
from app.utils.errors import (
    AppError,
    ConfigurationError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from app.utils.validators import (
    validate_country_code,
    validate_genre_ids,
    validate_language_code,
    validate_movie_search_query,
    validate_movie_sort_by,
    validate_number_range,
    validate_pagination_page,
    validate_release_year,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

_RETRYABLE_5XX_STATUS_CODES: frozenset[int] = frozenset({500, 502, 503, 504})
_MAX_BOUNDED_RETRIES: int = 3


class _InFlightRequest:
    """Coordination slot for deduplicating simultaneous identical TMDB cache-miss calls."""

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: dict[str, Any] | None = None
        self.error: BaseException | None = None


_in_flight_lock = threading.Lock()
_in_flight_requests: dict[str, _InFlightRequest] = {}

VALID_TRENDING_MEDIA_TYPES: frozenset[str] = frozenset({"all", "movie", "tv"})
VALID_TRENDING_WINDOWS: frozenset[str] = frozenset({"day", "week"})
ALLOWED_APPEND_TO_RESPONSE: frozenset[str] = frozenset(
    {
        "credits",
        "keywords",
        "videos",
        "images",
        "similar",
        "recommendations",
        "watch/providers",
        "release_dates",
        "content_ratings",
    }
)


def _get_tmdb_settings() -> dict[str, Any]:
    """Read and validate TMDB client settings from dynamic integration config / Flask app config."""
    from app.services.integration_config_service import get_active_credential

    token = get_active_credential("tmdb")
    if not token:
        raise ConfigurationError(
            message="TMDB is not configured on the server (TMDB_ACCESS_TOKEN missing)."
        )

    base_url = str(
        current_app.config.get("TMDB_BASE_URL", "https://api.themoviedb.org/3")
    ).strip().rstrip("/")
    if not (base_url.startswith("https://") or base_url.startswith("http://")):
        raise ConfigurationError(message="Invalid TMDB_BASE_URL configuration.")

    timeout = float(current_app.config.get("TMDB_REQUEST_TIMEOUT", 10))
    if timeout <= 0:
        timeout = 10.0

    cache_ttl = int(current_app.config.get("TMDB_CACHE_TTL", 3600))
    if cache_ttl <= 0:
        cache_ttl = 3600

    raw_retries = current_app.config.get("TMDB_MAX_RETRIES", 2)
    max_retries = max(0, min(int(raw_retries), _MAX_BOUNDED_RETRIES))

    raw_backoff = float(current_app.config.get("TMDB_RETRY_BACKOFF_SECONDS", 0.25))
    retry_backoff = max(0.0, min(raw_backoff, 2.0))

    raw_max_wait = float(current_app.config.get("TMDB_RETRY_MAX_WAIT_SECONDS", 2.0))
    retry_max_wait = max(0.0, min(raw_max_wait, 10.0))

    return {
        "token": token,
        "base_url": base_url,
        "timeout": timeout,
        "cache_ttl": cache_ttl,
        "max_retries": max_retries,
        "retry_backoff": retry_backoff,
        "retry_max_wait": retry_max_wait,
    }


def _validate_endpoint_path(endpoint: str) -> str:
    """Ensure endpoint is a safe relative TMDB path (never an arbitrary URL)."""
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValidationError(errors={"endpoint": "TMDB endpoint must be a non-empty string."})

    cleaned = endpoint.strip()
    if (
        not cleaned.startswith("/")
        or cleaned.startswith("//")
        or "://" in cleaned
        or ".." in cleaned
        or "?" in cleaned
        or "#" in cleaned
        or "@" in cleaned
        or any(ch.isspace() for ch in cleaned)
    ):
        raise ValidationError(errors={"endpoint": "Invalid TMDB endpoint path."})

    return cleaned


def normalize_query_params(params: dict[str, Any] | None) -> dict[str, str | int | float]:
    """Normalize query parameters into canonical sorted primitives for HTTP & cache keys."""
    if not params:
        return {}

    normalized: dict[str, str | int | float] = {}
    for key in sorted(params.keys()):
        value = params[key]
        if value is None:
            continue
        if isinstance(value, bool):
            normalized[key] = "true" if value else "false"
        elif isinstance(value, str):
            trimmed = value.strip()
            if trimmed:
                normalized[key] = trimmed
        elif isinstance(value, (int, float)):
            normalized[key] = value
        else:
            normalized[key] = str(value).strip()
    return normalized


def build_cache_key(endpoint: str, normalized_params: dict[str, Any] | None = None) -> str:
    """Build a deterministic cache key from a relative endpoint and normalized parameters."""
    safe_endpoint = _validate_endpoint_path(endpoint)
    params = normalize_query_params(normalized_params)
    if not params:
        return f"tmdb:{safe_endpoint}"
    encoded = urlencode(sorted(params.items()))
    return f"tmdb:{safe_endpoint}?{encoded}"


def _parse_retry_after(header_val: str | None) -> int:
    if header_val:
        stripped = header_val.strip()
        if stripped.isdigit():
            return max(1, int(stripped))
        try:
            parsed = float(stripped)
            if parsed > 0:
                return max(1, int(round(parsed)))
        except ValueError:
            pass
    return 60


def _compute_retry_delay(attempt: int, base_backoff: float, max_wait: float) -> float:
    if base_backoff <= 0 or max_wait <= 0:
        return 0.0
    return min(base_backoff * (2 ** attempt), max_wait)


def _execute_tmdb_http_with_retries(
    safe_endpoint: str,
    normalized_params: dict[str, Any],
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Perform the TMDB HTTP GET with bounded retries on transient errors and short 429s."""
    url = f"{settings['base_url']}{safe_endpoint}"
    headers = {
        "Authorization": f"Bearer {settings['token']}",
        "Accept": "application/json",
    }
    max_retries: int = settings["max_retries"]
    retry_backoff: float = settings["retry_backoff"]
    retry_max_wait: float = settings["retry_max_wait"]

    for attempt in range(max_retries + 1):
        try:
            response = requests.get(
                url,
                headers=headers,
                params=normalized_params,
                timeout=settings["timeout"],
                verify=True,
            )
        except requests.exceptions.Timeout as exc:
            logger.warning(
                "TMDB request timed out",
                extra={
                    "endpoint": safe_endpoint,
                    "attempt": attempt + 1,
                    "error_type": type(exc).__name__,
                },
            )
            if attempt < max_retries:
                delay = _compute_retry_delay(attempt, retry_backoff, retry_max_wait)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise AppError(
                message="TMDB request timed out. Please try again later.",
                status_code=504,
                code="TMDB_TIMEOUT",
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            logger.warning(
                "TMDB connection error",
                extra={
                    "endpoint": safe_endpoint,
                    "attempt": attempt + 1,
                    "error_type": type(exc).__name__,
                },
            )
            if attempt < max_retries:
                delay = _compute_retry_delay(attempt, retry_backoff, retry_max_wait)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise AppError(
                message="Unable to reach TMDB service. Please try again later.",
                status_code=503,
                code="TMDB_UNAVAILABLE",
            ) from exc
        except requests.exceptions.RequestException as exc:
            logger.warning(
                "TMDB network or transport error",
                extra={"endpoint": safe_endpoint, "error_type": type(exc).__name__},
            )
            raise AppError(
                message="Unable to reach TMDB service. Please try again later.",
                status_code=503,
                code="TMDB_UNAVAILABLE",
            ) from exc

        status_code = response.status_code
        if status_code in (401, 403):
            logger.error(
                "TMDB authorization rejected",
                extra={"endpoint": safe_endpoint, "status_code": status_code},
            )
            raise AppError(
                message="TMDB service authentication failed.",
                status_code=502,
                code="TMDB_AUTH_FAILED",
            )

        if status_code == 404:
            logger.info("TMDB resource not found", extra={"endpoint": safe_endpoint})
            raise NotFoundError(
                message="Requested TMDB resource was not found.",
                code="TMDB_NOT_FOUND",
            )

        if status_code == 429:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            logger.warning(
                "TMDB rate limit exceeded",
                extra={
                    "endpoint": safe_endpoint,
                    "attempt": attempt + 1,
                    "retry_after": retry_after,
                },
            )
            if attempt < max_retries and retry_after <= retry_max_wait and retry_max_wait > 0:
                time.sleep(float(retry_after))
                continue
            raise RateLimitError(
                message="TMDB rate limit exceeded. Please try again shortly.",
                retry_after=retry_after,
            )

        if status_code in _RETRYABLE_5XX_STATUS_CODES:
            logger.warning(
                "TMDB upstream transient error status",
                extra={
                    "endpoint": safe_endpoint,
                    "attempt": attempt + 1,
                    "status_code": status_code,
                },
            )
            if attempt < max_retries:
                delay = _compute_retry_delay(attempt, retry_backoff, retry_max_wait)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise AppError(
                message="TMDB upstream service returned an error.",
                status_code=502,
                code="TMDB_UPSTREAM_ERROR",
            )

        if status_code >= 400:
            logger.warning(
                "TMDB upstream error status",
                extra={"endpoint": safe_endpoint, "status_code": status_code},
            )
            raise AppError(
                message="TMDB upstream service returned an error.",
                status_code=502,
                code="TMDB_UPSTREAM_ERROR",
            )

        try:
            payload = response.json()
        except ValueError as exc:
            logger.warning(
                "TMDB returned non-JSON response",
                extra={"endpoint": safe_endpoint, "error_type": type(exc).__name__},
            )
            raise AppError(
                message="TMDB returned a malformed response.",
                status_code=502,
                code="TMDB_MALFORMED_RESPONSE",
            ) from exc

        if not isinstance(payload, dict) or payload.get("success") is False:
            logger.warning(
                "TMDB returned unexpected payload structure",
                extra={"endpoint": safe_endpoint},
            )
            raise AppError(
                message="TMDB returned a malformed response.",
                status_code=502,
                code="TMDB_MALFORMED_RESPONSE",
            )

        return payload

    raise AppError(
        message="TMDB upstream service returned an error.",
        status_code=502,
        code="TMDB_UPSTREAM_ERROR",
    )


def _validate_append_to_response(append_to_response: list[str] | tuple[str, ...] | str | None) -> str | None:
    if append_to_response is None:
        return None
    if isinstance(append_to_response, str):
        items = [part.strip() for part in append_to_response.split(",") if part.strip()]
    elif isinstance(append_to_response, (list, tuple)):
        items = [str(part).strip() for part in append_to_response if str(part).strip()]
    else:
        raise ValidationError(
            errors={"append_to_response": "append_to_response must be a list or comma-separated string."}
        )

    if not items:
        return None
    invalid = [item for item in items if item not in ALLOWED_APPEND_TO_RESPONSE]
    if invalid:
        raise ValidationError(
            errors={
                "append_to_response": f"Unsupported append_to_response values: {', '.join(invalid)}"
            }
        )
    deduped = list(dict.fromkeys(items))
    return ",".join(deduped)


def _fetch_tmdb(
    endpoint: str,
    *,
    params: dict[str, Any] | None = None,
    cache_key_extra: dict[str, Any] | None = None,
    ttl_seconds: int | None = None,
) -> dict[str, Any]:
    """Execute a cache-aside TMDB GET request with in-flight deduplication and bounded retries."""
    settings = _get_tmdb_settings()
    safe_endpoint = _validate_endpoint_path(endpoint)
    normalized_params = normalize_query_params(params)

    cache_params = dict(normalized_params)
    if cache_key_extra:
        cache_params.update(normalize_query_params(cache_key_extra))

    cache_key = build_cache_key(safe_endpoint, cache_params)

    cached = get_cached_response(cache_key)
    if cached is not None:
        logger.debug("TMDB cache hit", extra={"endpoint": safe_endpoint})
        return cached["response_data"]

    flight_key = f"{settings['base_url']}|{cache_key}"
    is_leader = False
    with _in_flight_lock:
        slot = _in_flight_requests.get(flight_key)
        if slot is None:
            slot = _InFlightRequest()
            _in_flight_requests[flight_key] = slot
            is_leader = True

    if not is_leader:
        wait_timeout = (
            settings["timeout"] * (settings["max_retries"] + 1)
            + settings["retry_max_wait"] * max(1, settings["max_retries"])
            + 2.0
        )
        if not slot.event.wait(timeout=wait_timeout):
            raise AppError(
                message="TMDB request timed out waiting for concurrent fetch.",
                status_code=504,
                code="TMDB_TIMEOUT",
            )
        if slot.error is not None:
            raise slot.error
        return copy.deepcopy(slot.result if slot.result is not None else {})

    try:
        payload = _execute_tmdb_http_with_retries(safe_endpoint, normalized_params, settings)
        effective_ttl = ttl_seconds if ttl_seconds is not None else settings["cache_ttl"]
        upsert_cache_entry(
            cache_key=cache_key,
            endpoint=safe_endpoint,
            query_params=cache_params,
            response_data=payload,
            ttl_seconds=effective_ttl,
        )
        logger.debug("TMDB cache populated", extra={"endpoint": safe_endpoint})
        slot.result = payload
        return copy.deepcopy(payload)
    except BaseException as exc:
        slot.error = exc
        raise
    finally:
        with _in_flight_lock:
            if _in_flight_requests.get(flight_key) is slot:
                _in_flight_requests.pop(flight_key, None)
        slot.event.set()


def search_movies(
    query: Any,
    *,
    page: Any = 1,
    year: Any = None,
    language: str = "en-US",
    region: str | None = None,
    include_adult: bool = False,
) -> dict[str, Any]:
    """Search TMDB movies by text query."""
    cleaned_query = validate_movie_search_query(query)
    validated_page = validate_pagination_page(page)
    validated_year = validate_release_year(year, field_name="year", required=False)
    validated_lang = validate_language_code(language, field_name="language")
    validated_region = (
        validate_country_code(region, field_name="region") if region is not None else None
    )

    params: dict[str, Any] = {
        "query": cleaned_query,
        "page": validated_page,
        "language": validated_lang,
        "include_adult": bool(include_adult),
    }
    if validated_year is not None:
        params["primary_release_year"] = validated_year
    if validated_region is not None:
        params["region"] = validated_region

    return _fetch_tmdb("/search/movie", params=params)


def search_tv(
    query: Any,
    *,
    page: Any = 1,
    first_air_date_year: Any = None,
    language: str = "en-US",
    include_adult: bool = False,
) -> dict[str, Any]:
    """Search TMDB TV shows by text query."""
    cleaned_query = validate_movie_search_query(query)
    validated_page = validate_pagination_page(page)
    validated_year = validate_release_year(
        first_air_date_year,
        field_name="first_air_date_year",
        required=False,
    )
    validated_lang = validate_language_code(language, field_name="language")

    params: dict[str, Any] = {
        "query": cleaned_query,
        "page": validated_page,
        "language": validated_lang,
        "include_adult": bool(include_adult),
    }
    if validated_year is not None:
        params["first_air_date_year"] = validated_year

    return _fetch_tmdb("/search/tv", params=params)


def search_multi(
    query: Any,
    *,
    page: Any = 1,
    language: str = "en-US",
    region: str | None = None,
    include_adult: bool = False,
) -> dict[str, Any]:
    """Search TMDB across movies, TV shows, and people."""
    cleaned_query = validate_movie_search_query(query)
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    validated_region = (
        validate_country_code(region, field_name="region") if region is not None else None
    )

    params: dict[str, Any] = {
        "query": cleaned_query,
        "page": validated_page,
        "language": validated_lang,
        "include_adult": bool(include_adult),
    }
    if validated_region is not None:
        params["region"] = validated_region

    return _fetch_tmdb("/search/multi", params=params)


def get_trending(
    media_type: str = "movie",
    time_window: str = "day",
    *,
    page: Any = 1,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch trending movies, TV shows, or all media from TMDB."""
    if not isinstance(media_type, str) or media_type.strip().lower() not in VALID_TRENDING_MEDIA_TYPES:
        raise ValidationError(
            errors={"media_type": "media_type must be one of: all, movie, tv."}
        )
    if (
        not isinstance(time_window, str)
        or time_window.strip().lower() not in VALID_TRENDING_WINDOWS
    ):
        raise ValidationError(
            errors={"time_window": "time_window must be one of: day, week."}
        )

    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    endpoint = f"/trending/{media_type.strip().lower()}/{time_window.strip().lower()}"

    return _fetch_tmdb(
        endpoint,
        params={"page": validated_page, "language": validated_lang},
    )


def get_popular_movies(
    *,
    page: Any = 1,
    language: str = "en-US",
    region: str | None = None,
) -> dict[str, Any]:
    """Fetch currently popular movies from TMDB."""
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"page": validated_page, "language": validated_lang}
    if region is not None:
        params["region"] = validate_country_code(region, field_name="region")
    return _fetch_tmdb("/movie/popular", params=params)


def get_popular_tv(
    *,
    page: Any = 1,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch currently popular TV shows from TMDB."""
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        "/tv/popular",
        params={"page": validated_page, "language": validated_lang},
    )


def get_upcoming_movies(
    *,
    page: Any = 1,
    language: str = "en-US",
    region: str | None = None,
) -> dict[str, Any]:
    """Fetch upcoming movie releases from TMDB, excluding already-released titles."""
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"page": validated_page, "language": validated_lang}
    if region is not None:
        params["region"] = validate_country_code(region, field_name="region")
    payload = _fetch_tmdb("/movie/upcoming", params=params)
    if not isinstance(payload, dict):
        return payload
    filtered = filter_upcoming_items(payload.get("results"))
    return {**payload, "results": filtered}


def get_now_playing_movies(
    *,
    page: Any = 1,
    language: str = "en-US",
    region: str | None = None,
) -> dict[str, Any]:
    """Fetch movies currently in theatres from TMDB."""
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"page": validated_page, "language": validated_lang}
    if region is not None:
        params["region"] = validate_country_code(region, field_name="region")
    return _fetch_tmdb("/movie/now_playing", params=params)


def _normalize_original_language(value: Any) -> str | None:
    """Validate and normalize an optional ISO 639-1/639-2 original language filter code."""
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    if not cleaned:
        return None
    if not cleaned.isalpha() or not (2 <= len(cleaned) <= 5):
        raise ValidationError(
            message="Validation failed",
            errors={"with_original_language": "Language code must be 2–5 letters (e.g. 'en', 'hi')."},
        )
    return cleaned


def discover_movies(
    *,
    page: Any = 1,
    sort_by: Any = "popularity.desc",
    year: Any = None,
    genre_ids: Any = None,
    language: str = "en-US",
    with_original_language: str | None = None,
    primary_release_date_gte: str | None = None,
    primary_release_date_lte: str | None = None,
    region: str | None = None,
    min_vote_average: float | None = None,
    vote_average_gte: float | None = None,
    min_vote_count: int | None = None,
    include_adult: bool = False,
) -> dict[str, Any]:
    """Discover TMDB movies with validated sorting and filtering parameters."""
    validated_page = validate_pagination_page(page)
    validated_sort = validate_movie_sort_by(sort_by)
    validated_year = validate_release_year(year, field_name="year", required=False)
    validated_genres = validate_genre_ids(genre_ids, field_name="genre_ids", required=False)
    validated_lang = validate_language_code(language, field_name="language")

    params: dict[str, Any] = {
        "page": validated_page,
        "sort_by": validated_sort,
        "language": validated_lang,
        "include_adult": bool(include_adult),
    }

    if validated_year is not None:
        params["primary_release_year"] = validated_year
    if validated_genres:
        params["with_genres"] = ",".join(str(gid) for gid in validated_genres)
    normalized_orig_lang = _normalize_original_language(with_original_language)
    if normalized_orig_lang:
        params["with_original_language"] = normalized_orig_lang
    if primary_release_date_gte is not None and str(primary_release_date_gte).strip():
        params["primary_release_date.gte"] = str(primary_release_date_gte).strip()[:10]
    if primary_release_date_lte is not None and str(primary_release_date_lte).strip():
        params["primary_release_date.lte"] = str(primary_release_date_lte).strip()[:10]
    if region is not None:
        params["region"] = validate_country_code(region, field_name="region")
    effective_min_vote = min_vote_average if min_vote_average is not None else vote_average_gte
    if effective_min_vote is not None:
        params["vote_average.gte"] = float(
            validate_number_range(effective_min_vote, "min_vote_average", min_val=0.0, max_val=10.0)
        )
    if min_vote_count is not None:
        params["vote_count.gte"] = int(
            validate_number_range(
                min_vote_count,
                "min_vote_count",
                min_val=0,
                max_val=1_000_000,
                integer_only=True,
            )
        )
    elif validated_sort == "vote_average.desc":
        params["vote_count.gte"] = 100

    return _fetch_tmdb("/discover/movie", params=params)


def get_movie_details(
    movie_id: Any,
    *,
    language: str = "en-US",
    append_to_response: list[str] | tuple[str, ...] | str | None = None,
) -> dict[str, Any]:
    """Fetch full details for a single movie by TMDB ID."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"language": validated_lang}

    appended = _validate_append_to_response(append_to_response)
    if appended:
        params["append_to_response"] = appended

    return _fetch_tmdb(f"/movie/{tid}", params=params)


def get_tv_details(
    tv_id: Any,
    *,
    language: str = "en-US",
    append_to_response: list[str] | tuple[str, ...] | str | None = None,
) -> dict[str, Any]:
    """Fetch full details for a single TV series by TMDB ID."""
    tid = validate_tmdb_id(tv_id, field_name="tv_id")
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"language": validated_lang}

    appended = _validate_append_to_response(append_to_response)
    if appended:
        params["append_to_response"] = appended

    return _fetch_tmdb(f"/tv/{tid}", params=params)


def validate_season_number(value: Any, *, field_name: str = "season_number") -> int:
    """Validate a TV season number (0 for Specials up to 200)."""
    if isinstance(value, bool):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be a non-negative integer."},
        )
    if isinstance(value, int):
        snum = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw.isdigit():
            raise ValidationError(
                message="Validation failed",
                errors={field_name: f"{field_name} must be a non-negative integer."},
            )
        snum = int(raw)
    else:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be a non-negative integer."},
        )

    if snum < 0 or snum > 200:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be between 0 and 200."},
        )
    return snum


def get_tv_season_details(
    tv_id: Any,
    season_number: Any,
    *,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch season details and episode list for a TV series from TMDB."""
    tid = validate_tmdb_id(tv_id, field_name="tv_id")
    snum = validate_season_number(season_number, field_name="season_number")
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(f"/tv/{tid}/season/{snum}", params={"language": validated_lang})


def get_movie_credits(movie_id: Any, *, language: str = "en-US") -> dict[str, Any]:
    """Fetch cast and crew credits for a movie."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(f"/movie/{tid}/credits", params={"language": validated_lang})


def get_movie_videos(movie_id: Any, *, language: str = "en-US") -> dict[str, Any]:
    """Fetch trailers and video metadata for a movie."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(f"/movie/{tid}/videos", params={"language": validated_lang})


def get_similar_movies(
    movie_id: Any,
    *,
    page: Any = 1,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch movies similar to the specified movie."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        f"/movie/{tid}/similar",
        params={"page": validated_page, "language": validated_lang},
    )


def get_movie_recommendations(
    movie_id: Any,
    *,
    page: Any = 1,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch TMDB movie recommendations based on a movie ID."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        f"/movie/{tid}/recommendations",
        params={"page": validated_page, "language": validated_lang},
    )


def get_movie_watch_providers(
    movie_id: Any,
    *,
    region: str | None = None,
) -> dict[str, Any]:
    """Fetch streaming/watch providers for a movie (optionally filtered by region)."""
    tid = validate_tmdb_id(movie_id, field_name="movie_id")
    validated_region = (
        validate_country_code(region, field_name="region") if region is not None else None
    )

    # Cache the full multi-region upstream response once and slice region in memory
    payload = _fetch_tmdb(f"/movie/{tid}/watch/providers")
    if validated_region:
        results = payload.get("results") or {}
        return {
            "id": payload.get("id", tid),
            "region": validated_region,
            "results": results.get(validated_region) or {},
        }
    return payload


def get_tv_watch_providers(
    tv_id: Any,
    *,
    region: str | None = None,
) -> dict[str, Any]:
    """Fetch streaming/watch providers for a TV series (optionally filtered by region)."""
    tid = validate_tmdb_id(tv_id, field_name="tv_id")
    validated_region = (
        validate_country_code(region, field_name="region") if region is not None else None
    )

    payload = _fetch_tmdb(f"/tv/{tid}/watch/providers")
    if validated_region:
        results = payload.get("results") or {}
        return {
            "id": payload.get("id", tid),
            "region": validated_region,
            "results": results.get(validated_region) or {},
        }
    return payload


def get_movie_genres(*, language: str = "en-US") -> dict[str, Any]:
    """Fetch the official TMDB list of movie genres."""
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb("/genre/movie/list", params={"language": validated_lang})


def get_tv_genres(*, language: str = "en-US") -> dict[str, Any]:
    """Fetch the official TMDB list of TV genres."""
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb("/genre/tv/list", params={"language": validated_lang})


def get_movie_provider_catalog(
    *,
    watch_region: str | None = None,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch the cached official TMDB movie streaming provider catalog (names, IDs, logo paths)."""
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"language": validated_lang}
    if watch_region is not None:
        params["watch_region"] = validate_country_code(watch_region, field_name="watch_region")
    return _fetch_tmdb("/watch/providers/movie", params=params, ttl_seconds=604800)


def get_tv_provider_catalog(
    *,
    watch_region: str | None = None,
    language: str = "en-US",
) -> dict[str, Any]:
    """Fetch the cached official TMDB TV streaming provider catalog (names, IDs, logo paths)."""
    validated_lang = validate_language_code(language, field_name="language")
    params: dict[str, Any] = {"language": validated_lang}
    if watch_region is not None:
        params["watch_region"] = validate_country_code(watch_region, field_name="watch_region")
    return _fetch_tmdb("/watch/providers/tv", params=params, ttl_seconds=604800)


def discover_tv(
    *,
    page: Any = 1,
    sort_by: Any = "popularity.desc",
    year: Any = None,
    first_air_date_year: Any = None,
    genre_ids: Any = None,
    language: str = "en-US",
    with_original_language: str | None = None,
    min_vote_average: float | None = None,
    vote_average_gte: float | None = None,
    include_adult: bool = False,
) -> dict[str, Any]:
    """Discover TMDB TV shows with validated sorting and filtering parameters."""
    validated_page = validate_pagination_page(page)
    validated_sort = validate_movie_sort_by(sort_by)
    effective_year = first_air_date_year if first_air_date_year is not None else year
    validated_year = validate_release_year(effective_year, field_name="year", required=False)
    validated_genres = validate_genre_ids(genre_ids, field_name="genre_ids", required=False)
    validated_lang = validate_language_code(language, field_name="language")
    normalized_orig_lang = _normalize_original_language(with_original_language)

    params: dict[str, Any] = {
        "page": validated_page,
        "sort_by": validated_sort,
        "language": validated_lang,
        "include_adult": bool(include_adult),
    }
    if validated_year is not None:
        params["first_air_date_year"] = validated_year
    if validated_genres:
        params["with_genres"] = ",".join(str(gid) for gid in validated_genres)
    if normalized_orig_lang:
        params["with_original_language"] = normalized_orig_lang
    effective_min_vote = min_vote_average if min_vote_average is not None else vote_average_gte
    if effective_min_vote is not None:
        params["vote_average.gte"] = float(
            validate_number_range(effective_min_vote, "min_vote_average", min_val=0.0, max_val=10.0)
        )
    if validated_sort == "vote_average.desc":
        params["vote_count.gte"] = 100
    return _fetch_tmdb("/discover/tv", params=params)


def search_people(
    query: Any,
    *,
    page: Any = 1,
    language: str = "en-US",
    include_adult: bool = False,
) -> dict[str, Any]:
    """Search TMDB actors, directors, and filmmakers."""
    validated_query = validate_movie_search_query(query, field_name="query")
    validated_page = validate_pagination_page(page)
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        "/search/person",
        params={
            "query": validated_query,
            "page": validated_page,
            "language": validated_lang,
            "include_adult": bool(include_adult),
        },
    )


def get_person_details(person_id: Any, *, language: str = "en-US") -> dict[str, Any]:
    """Fetch TMDB person profile and combined movie/TV credits."""
    pid = validate_tmdb_id(person_id, field_name="person_id")
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        f"/person/{pid}",
        params={
            "language": validated_lang,
            "append_to_response": "combined_credits",
        },
    )


def get_collection_details(collection_id: Any, *, language: str = "en-US") -> dict[str, Any]:
    """Fetch TMDB collection metadata and ordered parts for franchise/sequel detection."""
    cid = validate_tmdb_id(collection_id, field_name="collection_id")
    validated_lang = validate_language_code(language, field_name="language")
    return _fetch_tmdb(
        f"/collection/{cid}",
        params={"language": validated_lang},
    )
