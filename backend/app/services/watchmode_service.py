"""Official Watchmode Developer API client for title-specific streaming direct links."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import urlparse

import requests
from flask import current_app, has_app_context
from pymongo.errors import PyMongoError

from app.models.movie_cache_model import get_cached_response, upsert_cache_entry
from app.models.user_model import utc_now
from app.utils.errors import AppError, ValidationError
from app.utils.validators import validate_country_code, validate_media_type, validate_tmdb_id

logger = logging.getLogger(__name__)

_INTERMEDIARY_DOMAINS: tuple[str, ...] = (
    "themoviedb.org",
    "tmdb.org",
    "justwatch.com",
    "watchmode.com",
)
_GENERIC_ROOT_PATHS: frozenset[str] = frozenset(
    {
        "",
        "/",
        "/in",
        "/us",
        "/gb",
        "/en",
        "/home",
        "/browse",
        "/movies",
        "/shows",
        "/tv",
        "/explore",
        "/search",
        "/results",
        "/store",
        "/store/movies",
        "/gp/video/storefront",
    }
)
_NON_TITLE_QUERY_KEYS: frozenset[str] = frozenset({"q", "query", "search", "search_query"})
_WATCHMODE_TYPE_MAP: dict[str, str] = {
    "sub": "subscription",
    "subscription": "subscription",
    "free": "free",
    "ads": "free_with_ads",
    "tve": "free_with_ads",
    "rent": "rent",
    "buy": "buy",
}


class _InFlightWatchmodeSlot:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.outcome: dict[str, Any] | None = None


_in_flight_lock = threading.Lock()
_in_flight_requests: dict[str, _InFlightWatchmodeSlot] = {}
_state_lock = threading.Lock()
_account_states: dict[str, dict[str, Any]] = {}
_title_cooldowns: dict[str, float] = {}


_sources_in_flight_lock = threading.Lock()
_sources_in_flight_slots: dict[str, _InFlightWatchmodeSlot] = {}


def reset_watchmode_runtime_state() -> None:
    """Clear in-memory Watchmode singleflight, quota, and cooldown state (primarily for tests)."""
    with _in_flight_lock:
        _in_flight_requests.clear()
    with _sources_in_flight_lock:
        _sources_in_flight_slots.clear()
    with _state_lock:
        _account_states.clear()
        _title_cooldowns.clear()


def _get_watchmode_settings() -> dict[str, Any]:
    if not has_app_context():
        return {
            "api_key": "",
            "base_url": "https://api.watchmode.com/v1",
            "timeout": 8.0,
            "cache_ttl": 21600,
            "sources_cache_ttl": 604800,
            "fetch_source_logos": True,
            "cooldown_seconds": 300,
            "quota_reset_seconds": 0,
        }

    from app.services.integration_config_service import get_active_credential

    api_key = get_active_credential("watchmode")
    base_url = (
        str(current_app.config.get("WATCHMODE_BASE_URL", "https://api.watchmode.com/v1"))
        .strip()
        .rstrip("/")
    )
    timeout = float(current_app.config.get("WATCHMODE_REQUEST_TIMEOUT", 8.0))
    if timeout <= 0:
        timeout = 8.0
    cache_ttl = int(current_app.config.get("WATCHMODE_CACHE_TTL", 21600))
    if cache_ttl <= 0:
        cache_ttl = 21600
    sources_cache_ttl = int(current_app.config.get("WATCHMODE_SOURCES_CACHE_TTL", 604800))
    if sources_cache_ttl <= 0:
        sources_cache_ttl = 604800
    fetch_source_logos = bool(current_app.config.get("WATCHMODE_FETCH_SOURCE_LOGOS", True))
    cooldown_seconds = max(0, int(current_app.config.get("WATCHMODE_ERROR_COOLDOWN_SECONDS", 300)))
    quota_reset_seconds = max(0, int(current_app.config.get("WATCHMODE_QUOTA_RESET_SECONDS", 0)))

    return {
        "api_key": api_key,
        "base_url": base_url,
        "timeout": timeout,
        "cache_ttl": cache_ttl,
        "sources_cache_ttl": sources_cache_ttl,
        "fetch_source_logos": fetch_source_logos,
        "cooldown_seconds": cooldown_seconds,
        "quota_reset_seconds": quota_reset_seconds,
    }


def _account_scope_key(base_url: str, api_key: str) -> str:
    """Hash API key so runtime state scopes cleanly per account without storing credentials."""
    key_digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    return f"{base_url}|{key_digest}"


def _get_header_ci(headers: Any, name: str) -> str | None:
    if not headers or not hasattr(headers, "items"):
        return None
    target = name.lower()
    for k, v in headers.items():
        if isinstance(k, str) and k.lower() == target:
            return None if v is None else str(v).strip()
    return None


def _parse_non_negative_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or not stripped.isdigit():
            return None
        return int(stripped)
    return None


def _next_utc_month_start(now_utc: datetime) -> datetime:
    if now_utc.month == 12:
        return datetime(now_utc.year + 1, 1, 1, tzinfo=timezone.utc)
    return datetime(now_utc.year, now_utc.month + 1, 1, tzinfo=timezone.utc)


def _compute_quota_reset_at(now_utc: datetime, reset_seconds: int) -> datetime:
    month_reset = _next_utc_month_start(now_utc)
    if reset_seconds > 0:
        configured_reset = now_utc + timedelta(seconds=reset_seconds)
        return configured_reset if configured_reset < month_reset else month_reset
    return month_reset


def _default_account_state() -> dict[str, Any]:
    return {
        "account_quota": None,
        "account_quota_used": None,
        "account_quota_remaining": None,
        "quota_exhausted": False,
        "exhausted_period": None,
        "quota_reset_at_utc": None,
        "rate_limit_limit": None,
        "rate_limit_remaining": None,
        "cooldown_until_mono": 0.0,
        "cooldown_expires_at_utc": None,
        "cooldown_reason": None,
        "last_checked_at": None,
    }


def _refresh_account_state_locked(account_key: str) -> dict[str, Any]:
    state = _account_states.setdefault(account_key, _default_account_state())
    now_utc = utc_now()
    now_mono = time.monotonic()

    if state["quota_exhausted"]:
        current_period = (now_utc.year, now_utc.month)
        reset_at = state.get("quota_reset_at_utc")
        if (
            state.get("exhausted_period") != current_period
            or (isinstance(reset_at, datetime) and now_utc >= reset_at)
        ):
            state["quota_exhausted"] = False
            state["exhausted_period"] = None
            state["quota_reset_at_utc"] = None
            state["account_quota_used"] = 0 if state["account_quota"] is not None else None
            state["account_quota_remaining"] = state["account_quota"]

    if state["cooldown_until_mono"] > 0.0 and now_mono >= state["cooldown_until_mono"]:
        state["cooldown_until_mono"] = 0.0
        state["cooldown_expires_at_utc"] = None
        state["cooldown_reason"] = None

    return state


def _record_response_headers_locked(
    state: dict[str, Any],
    headers: Any,
    *,
    quota_reset_seconds: int,
) -> bool:
    """Update tracked quota & rate-limit state from Watchmode response headers. Returns quota_exhausted."""
    now_utc = utc_now()
    quota = _parse_non_negative_int(_get_header_ci(headers, "X-Account-Quota"))
    used = _parse_non_negative_int(_get_header_ci(headers, "X-Account-Quota-Used"))
    rl_limit = _parse_non_negative_int(_get_header_ci(headers, "X-RateLimit-Limit"))
    rl_remaining = _parse_non_negative_int(_get_header_ci(headers, "X-RateLimit-Remaining"))

    if quota is not None:
        state["account_quota"] = quota
    if used is not None:
        state["account_quota_used"] = used
    if rl_limit is not None:
        state["rate_limit_limit"] = rl_limit
    if rl_remaining is not None:
        state["rate_limit_remaining"] = rl_remaining
    state["last_checked_at"] = now_utc.isoformat()

    eff_quota = state.get("account_quota")
    eff_used = state.get("account_quota_used")
    if isinstance(eff_quota, int) and isinstance(eff_used, int) and eff_quota > 0:
        remaining = max(0, eff_quota - eff_used)
        state["account_quota_remaining"] = remaining
        if eff_used >= eff_quota:
            state["quota_exhausted"] = True
            state["exhausted_period"] = (now_utc.year, now_utc.month)
            state["quota_reset_at_utc"] = _compute_quota_reset_at(now_utc, quota_reset_seconds)
        else:
            state["quota_exhausted"] = False
            state["exhausted_period"] = None
            state["quota_reset_at_utc"] = None

    return bool(state["quota_exhausted"])


def _activate_global_cooldown_locked(
    state: dict[str, Any],
    *,
    seconds: int,
    reason: str,
) -> None:
    if seconds <= 0:
        return
    now_mono = time.monotonic()
    now_utc = utc_now()
    state["cooldown_until_mono"] = now_mono + seconds
    state["cooldown_expires_at_utc"] = now_utc + timedelta(seconds=seconds)
    state["cooldown_reason"] = reason


def _build_public_status(state: dict[str, Any], *, configured: bool) -> dict[str, Any]:
    now_mono = time.monotonic()
    cooldown_remaining = max(0, int(round(state["cooldown_until_mono"] - now_mono)))
    cooldown_active = state["cooldown_until_mono"] > now_mono
    quota_exhausted = bool(state["quota_exhausted"])

    if not configured:
        runtime_state = "unconfigured"
    elif quota_exhausted:
        runtime_state = "quota_exhausted"
    elif cooldown_active:
        runtime_state = "cooldown"
    else:
        runtime_state = "available"

    reset_at = state.get("quota_reset_at_utc")
    cooldown_exp = state.get("cooldown_expires_at_utc")
    return {
        "configured": configured,
        "state": runtime_state,
        "account_quota": state.get("account_quota"),
        "account_quota_used": state.get("account_quota_used"),
        "account_quota_remaining": state.get("account_quota_remaining"),
        "quota_exhausted": quota_exhausted,
        "quota_reset_at": reset_at.isoformat() if isinstance(reset_at, datetime) else None,
        "rate_limit_limit": state.get("rate_limit_limit"),
        "rate_limit_remaining": state.get("rate_limit_remaining"),
        "cooldown_active": cooldown_active,
        "cooldown_remaining_seconds": cooldown_remaining,
        "cooldown_expires_at": cooldown_exp.isoformat() if isinstance(cooldown_exp, datetime) else None,
        "cooldown_reason": state.get("cooldown_reason") if cooldown_active else None,
        "last_checked_at": state.get("last_checked_at"),
    }


def get_watchmode_status() -> dict[str, Any]:
    """Return secret-free runtime quota, cooldown, and availability status for Watchmode."""
    settings = _get_watchmode_settings()
    configured = bool(settings["api_key"] and settings["base_url"].startswith(("https://", "http://")))
    if not configured:
        return _build_public_status(_default_account_state(), configured=False)

    account_key = _account_scope_key(settings["base_url"], settings["api_key"])
    with _state_lock:
        state = _refresh_account_state_locked(account_key)
        return _build_public_status(state, configured=True)


def _host_matches_domain(host: str, domain: str) -> bool:
    normalized = host.lower().strip(".")
    return normalized == domain or normalized.endswith(f".{domain}")


def is_verified_direct_provider_url(raw_url: Any) -> str | None:
    """
    Validate that a URL is an actual provider-specific HTTP/HTTPS title destination.

    Rejects:
    - Non-strings, placeholder messages (e.g. 'Deeplinks available for paid plans only.'),
    - Non-HTTP(S) schemes (javascript:, app schemes, etc.),
    - TMDB / JustWatch / Watchmode intermediary redirects,
    - Bare generic streaming platform homepages without a title path or query parameter.
    """
    if not isinstance(raw_url, str):
        return None
    candidate = raw_url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    if "paid plans only" in candidate.lower():
        return None

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None

    host = (parsed.hostname or "").lower()
    if not host or "." not in host:
        return None
    if any(_host_matches_domain(host, domain) for domain in _INTERMEDIARY_DOMAINS):
        return None

    normalized_path = (parsed.path or "").rstrip("/").lower()
    if normalized_path in _GENERIC_ROOT_PATHS and not parsed.query:
        return None
    if any(normalized_path.startswith(prefix) for prefix in ("/search", "/results")):
        return None
    if parsed.query:
        query_keys = {part.split("=", 1)[0].strip().lower() for part in parsed.query.split("&") if part}
        if query_keys & _NON_TITLE_QUERY_KEYS:
            return None

    return candidate


def is_valid_app_deep_link(raw_url: Any) -> str | None:
    """Validate optional Watchmode mobile deep link (ios_url / android_url) without placeholders."""
    if not isinstance(raw_url, str):
        return None
    candidate = raw_url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    if "paid plans only" in candidate.lower():
        return None

    parsed = urlparse(candidate)
    if not parsed.scheme or (not parsed.netloc and not parsed.path):
        return None
    if parsed.scheme.lower() in {"javascript", "data", "vbscript", "file"}:
        return None
    host = (parsed.hostname or "").lower()
    if host and any(_host_matches_domain(host, domain) for domain in _INTERMEDIARY_DOMAINS):
        return None
    return candidate


def _tokenize_title(value: Any) -> set[str]:
    if not isinstance(value, str):
        return set()
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", value.lower())
        if len(tok) > 1 or tok.isdigit()
    }


def _titles_are_compatible(
    *,
    expected_titles: list[str],
    wm_title: Any,
    wm_original_title: Any,
) -> bool:
    expected_clean = [t.strip().lower() for t in expected_titles if isinstance(t, str) and t.strip()]
    wm_clean = [t.strip().lower() for t in (wm_title, wm_original_title) if isinstance(t, str) and t.strip()]
    if not expected_clean or not wm_clean:
        return True

    for exp in expected_clean:
        for got in wm_clean:
            if exp == got or exp in got or got in exp:
                return True

    exp_tokens: set[str] = set()
    for exp in expected_clean:
        exp_tokens |= _tokenize_title(exp)
    wm_tokens: set[str] = set()
    for got in wm_clean:
        wm_tokens |= _tokenize_title(got)

    # Non-Latin titles (no ASCII tokens) rely on strict TMDB ID + media type + release year checks
    if not exp_tokens or not wm_tokens:
        return True

    return bool(exp_tokens & wm_tokens)


def _validate_watchmode_match(
    payload: dict[str, Any],
    *,
    tmdb_id: int,
    media_type: str,
    expected_titles: list[str] | None = None,
    expected_year: int | None = None,
) -> bool:
    wm_tmdb_id = payload.get("tmdb_id")
    if wm_tmdb_id is not None:
        try:
            if int(wm_tmdb_id) != tmdb_id:
                return False
        except (TypeError, ValueError):
            return False

    wm_tmdb_type = str(payload.get("tmdb_type") or "").strip().lower()
    if wm_tmdb_type and wm_tmdb_type != media_type:
        return False

    wm_type = str(payload.get("type") or "").strip().lower()
    if wm_type:
        if media_type == "movie" and wm_type.startswith("tv"):
            return False
        if media_type == "tv" and wm_type == "movie":
            return False

    wm_year = payload.get("year")
    if expected_year is not None and wm_year is not None:
        try:
            if abs(int(wm_year) - int(expected_year)) > 1:
                return False
        except (TypeError, ValueError):
            pass

    if expected_titles:
        if not _titles_are_compatible(
            expected_titles=expected_titles,
            wm_title=payload.get("title"),
            wm_original_title=payload.get("original_title"),
        ):
            return False

    return True


def build_watchmode_cache_key(media_type: str, tmdb_id: int, country: str) -> str:
    """Build deterministic Watchmode cache key scoped by media_type, tmdb_id, and country."""
    mtype = validate_media_type(media_type, "media_type")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    cc = validate_country_code(country, field_name="country")
    return f"watchmode:{mtype}:{tid}:country={cc}"


def _response_mentions_quota(response: Any) -> bool:
    try:
        body = response.json()
        if isinstance(body, dict):
            text = " ".join(str(v) for v in body.values()).lower()
            if "quota" in text:
                return True
    except (ValueError, TypeError, AttributeError):
        pass
    raw_text = getattr(response, "text", None)
    if isinstance(raw_text, str) and "quota" in raw_text.lower():
        return True
    return False


def _fetch_watchmode_title_sources(
    *,
    media_type: str,
    tmdb_id: int,
    country: str,
) -> dict[str, Any]:
    """
    Fetch and cache Watchmode title details+sources by TMDB ID and region.

    Returns an outcome dictionary:
    {"ok": bool, "reason": str | None, "cache_hit": bool, "data": dict | None, "quota_status": dict}
    """
    settings = _get_watchmode_settings()
    if not settings["api_key"] or not settings["base_url"].startswith(("https://", "http://")):
        return {
            "ok": False,
            "reason": "watchmode_unconfigured",
            "cache_hit": False,
            "data": None,
            "quota_status": _build_public_status(_default_account_state(), configured=False),
        }

    account_key = _account_scope_key(settings["base_url"], settings["api_key"])
    cache_key = build_watchmode_cache_key(media_type, tmdb_id, country)
    flight_key = f"{account_key}|{cache_key}"

    # 1. Serve cached Watchmode response without consuming API credits (even if quota/cooldown active)
    try:
        cached = get_cached_response(cache_key)
        if cached is not None and isinstance(cached.get("response_data"), dict):
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                status_snapshot = _build_public_status(state, configured=True)
            return {
                "ok": True,
                "reason": None,
                "cache_hit": True,
                "data": cached["response_data"],
                "quota_status": status_snapshot,
            }
    except (PyMongoError, AppError) as exc:
        logger.warning(
            "Unable to read Watchmode cache; continuing",
            extra={"error_type": type(exc).__name__},
        )

    # 2. Check monthly quota exhaustion & cooldowns before hitting Watchmode API
    now_mono = time.monotonic()
    with _state_lock:
        state = _refresh_account_state_locked(account_key)
        if state["quota_exhausted"]:
            logger.info("Watchmode monthly quota exhausted; using TMDB fallback without API call")
            return {
                "ok": False,
                "reason": "quota_exhausted",
                "cache_hit": False,
                "data": None,
                "quota_status": _build_public_status(state, configured=True),
            }
        if state["cooldown_until_mono"] > now_mono:
            logger.debug(
                "Watchmode global cooldown active; skipping upstream call",
                extra={"cooldown_reason": state.get("cooldown_reason")},
            )
            return {
                "ok": False,
                "reason": "cooldown_active",
                "cache_hit": False,
                "data": None,
                "quota_status": _build_public_status(state, configured=True),
            }
        title_until = _title_cooldowns.get(flight_key, 0.0)
        if title_until > now_mono:
            return {
                "ok": False,
                "reason": "not_found",
                "cache_hit": False,
                "data": None,
                "quota_status": _build_public_status(state, configured=True),
            }
        if title_until:
            _title_cooldowns.pop(flight_key, None)

    is_leader = False
    with _in_flight_lock:
        slot = _in_flight_requests.get(flight_key)
        if slot is None:
            slot = _InFlightWatchmodeSlot()
            _in_flight_requests[flight_key] = slot
            is_leader = True

    if not is_leader:
        slot.event.wait(timeout=settings["timeout"] + 2.0)
        if isinstance(slot.outcome, dict):
            return copy.deepcopy(slot.outcome)
        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            status_snapshot = _build_public_status(state, configured=True)
        return {
            "ok": False,
            "reason": "upstream_error",
            "cache_hit": False,
            "data": None,
            "quota_status": status_snapshot,
        }

    endpoint = f"/title/{media_type}-{tmdb_id}/details/"
    url = f"{settings['base_url']}{endpoint}"
    headers = {
        "X-API-Key": settings["api_key"],
        "Accept": "application/json",
    }
    params = {
        "append_to_response": "sources",
        "regions": country,
    }

    outcome: dict[str, Any]
    try:
        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=(min(3.5, settings["timeout"]), settings["timeout"]),
            verify=True,
        )

        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            quota_hit = _record_response_headers_locked(
                state,
                getattr(response, "headers", None),
                quota_reset_seconds=settings["quota_reset_seconds"],
            )

        if response.status_code == 404:
            logger.info(
                "Watchmode title not found (404); falling back to TMDB",
                extra={"tmdb_id": tmdb_id, "media_type": media_type, "country": country},
            )
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                if settings["cooldown_seconds"] > 0:
                    _title_cooldowns[flight_key] = time.monotonic() + settings["cooldown_seconds"]
                status_snapshot = _build_public_status(state, configured=True)
            outcome = {
                "ok": False,
                "reason": "not_found",
                "cache_hit": False,
                "data": None,
                "quota_status": status_snapshot,
            }
            slot.outcome = outcome
            return copy.deepcopy(outcome)

        if response.status_code == 402 or (
            response.status_code in {403, 429}
            and (quota_hit or _response_mentions_quota(response))
        ):
            logger.warning(
                "Watchmode monthly quota exhausted; switching to TMDB fallback",
                extra={"status_code": response.status_code, "country": country},
            )
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                now_utc = utc_now()
                state["quota_exhausted"] = True
                state["exhausted_period"] = (now_utc.year, now_utc.month)
                if state["quota_reset_at_utc"] is None:
                    state["quota_reset_at_utc"] = _compute_quota_reset_at(
                        now_utc, settings["quota_reset_seconds"]
                    )
                if isinstance(state.get("account_quota"), int):
                    state["account_quota_used"] = state["account_quota"]
                    state["account_quota_remaining"] = 0
                status_snapshot = _build_public_status(state, configured=True)
            outcome = {
                "ok": False,
                "reason": "quota_exhausted",
                "cache_hit": False,
                "data": None,
                "quota_status": status_snapshot,
            }
            slot.outcome = outcome
            return copy.deepcopy(outcome)

        if response.status_code == 429:
            retry_after = _parse_non_negative_int(
                _get_header_ci(getattr(response, "headers", None), "Retry-After")
            )
            cooldown_wait = (
                min(max(1, retry_after), 3600)
                if retry_after is not None and retry_after > 0
                else settings["cooldown_seconds"]
            )
            logger.warning(
                "Watchmode rate-limited (429); activating cooldown and TMDB fallback",
                extra={"cooldown_seconds": cooldown_wait, "country": country},
            )
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                _activate_global_cooldown_locked(
                    state,
                    seconds=cooldown_wait,
                    reason="rate_limited",
                )
                status_snapshot = _build_public_status(state, configured=True)
            outcome = {
                "ok": False,
                "reason": "rate_limited",
                "cache_hit": False,
                "data": None,
                "quota_status": status_snapshot,
            }
            slot.outcome = outcome
            return copy.deepcopy(outcome)

        if response.status_code != 200:
            logger.warning(
                "Watchmode returned non-200 status; activating cooldown and TMDB fallback",
                extra={"status_code": response.status_code, "country": country},
            )
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                _activate_global_cooldown_locked(
                    state,
                    seconds=settings["cooldown_seconds"],
                    reason=f"http_{response.status_code}",
                )
                status_snapshot = _build_public_status(state, configured=True)
            outcome = {
                "ok": False,
                "reason": "upstream_error",
                "cache_hit": False,
                "data": None,
                "quota_status": status_snapshot,
            }
            slot.outcome = outcome
            return copy.deepcopy(outcome)

        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("id"):
            logger.warning("Watchmode returned malformed payload; falling back to TMDB")
            with _state_lock:
                state = _refresh_account_state_locked(account_key)
                _activate_global_cooldown_locked(
                    state,
                    seconds=settings["cooldown_seconds"],
                    reason="malformed_response",
                )
                status_snapshot = _build_public_status(state, configured=True)
            outcome = {
                "ok": False,
                "reason": "upstream_error",
                "cache_hit": False,
                "data": None,
                "quota_status": status_snapshot,
            }
            slot.outcome = outcome
            return copy.deepcopy(outcome)

        fetched_at = utc_now().isoformat()
        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            status_snapshot = _build_public_status(state, configured=True)

        cached_doc = {
            "watchmode_id": payload.get("id"),
            "tmdb_id": payload.get("tmdb_id"),
            "tmdb_type": payload.get("tmdb_type"),
            "type": payload.get("type"),
            "title": payload.get("title"),
            "original_title": payload.get("original_title"),
            "year": payload.get("year"),
            "sources": payload.get("sources") if isinstance(payload.get("sources"), list) else [],
            "quota": {
                "account_quota": status_snapshot.get("account_quota"),
                "account_quota_used": status_snapshot.get("account_quota_used"),
                "rate_limit_remaining": status_snapshot.get("rate_limit_remaining"),
            },
            "fetched_at": fetched_at,
        }
        try:
            upsert_cache_entry(
                cache_key=cache_key,
                endpoint=endpoint,
                query_params={"media_type": media_type, "tmdb_id": tmdb_id, "country": country},
                response_data=cached_doc,
                ttl_seconds=settings["cache_ttl"],
            )
        except (PyMongoError, AppError) as exc:
            logger.warning(
                "Failed to cache Watchmode payload",
                extra={"error_type": type(exc).__name__},
            )

        outcome = {
            "ok": True,
            "reason": None,
            "cache_hit": False,
            "data": cached_doc,
            "quota_status": status_snapshot,
        }
        slot.outcome = outcome
        return copy.deepcopy(outcome)
    except requests.exceptions.Timeout as exc:
        logger.warning(
            "Watchmode request timed out; activating cooldown and TMDB fallback",
            extra={"error_type": type(exc).__name__, "country": country},
        )
        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            _activate_global_cooldown_locked(
                state,
                seconds=settings["cooldown_seconds"],
                reason="timeout",
            )
            status_snapshot = _build_public_status(state, configured=True)
        outcome = {
            "ok": False,
            "reason": "timeout",
            "cache_hit": False,
            "data": None,
            "quota_status": status_snapshot,
        }
        slot.outcome = outcome
        return copy.deepcopy(outcome)
    except (requests.exceptions.RequestException, ValueError) as exc:
        logger.warning(
            "Watchmode request failed; activating cooldown and TMDB fallback",
            extra={"error_type": type(exc).__name__, "country": country},
        )
        reason = "connection_error" if isinstance(exc, requests.exceptions.ConnectionError) else "upstream_error"
        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            _activate_global_cooldown_locked(
                state,
                seconds=settings["cooldown_seconds"],
                reason=reason,
            )
            status_snapshot = _build_public_status(state, configured=True)
        outcome = {
            "ok": False,
            "reason": reason,
            "cache_hit": False,
            "data": None,
            "quota_status": status_snapshot,
        }
        slot.outcome = outcome
        return copy.deepcopy(outcome)
    finally:
        with _in_flight_lock:
            if _in_flight_requests.get(flight_key) is slot:
                _in_flight_requests.pop(flight_key, None)
        slot.event.set()


_TMDB_RELATIVE_IMAGE_RE = re.compile(
    r"^/[A-Za-z0-9][A-Za-z0-9_.\-/]*\.(?:png|jpe?g|webp|svg)$", re.IGNORECASE
)


def is_verified_image_url(raw_url: Any) -> str | None:
    """
    Validate a streaming provider logo/icon URL or TMDB relative image path.

    Rejects non-strings, whitespace/control strings, paid-plan placeholders,
    dangerous schemes (javascript:, data:), and unverified relative paths.
    """
    if not isinstance(raw_url, str):
        return None
    candidate = raw_url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None
    if "paid plans only" in candidate.lower():
        return None

    if _TMDB_RELATIVE_IMAGE_RE.match(candidate) and ".." not in candidate:
        return candidate

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    host = (parsed.hostname or "").lower()
    if not host or "." not in host:
        return None
    normalized_path = (parsed.path or "").strip()
    if not normalized_path or normalized_path == "/":
        return None
    return candidate


def _fetch_watchmode_source_logos(settings: dict[str, Any]) -> dict[str, dict[str, str]]:
    """
    Load Watchmode provider source logos (source_id/name -> verified logo_100px URL),
    backed by MongoDB cache for 7 days. Never raises or disrupts title lookups.
    """
    empty: dict[str, dict[str, str]] = {"by_id": {}, "by_name": {}}
    if not settings["api_key"] or not settings["base_url"].startswith(("https://", "http://")):
        return empty

    cache_key = "watchmode:sources:catalog"
    try:
        cached = get_cached_response(cache_key)
        if cached is not None and isinstance(cached.get("response_data"), dict):
            data = cached["response_data"]
            if isinstance(data.get("by_id"), dict) and isinstance(data.get("by_name"), dict):
                return data
    except (PyMongoError, AppError) as exc:
        logger.debug("Unable to read Watchmode sources cache", extra={"error_type": type(exc).__name__})

    if not settings.get("fetch_source_logos", True):
        return empty

    account_key = _account_scope_key(settings["base_url"], settings["api_key"])
    now_mono = time.monotonic()
    with _state_lock:
        state = _refresh_account_state_locked(account_key)
        if state["quota_exhausted"] or state["cooldown_until_mono"] > now_mono:
            return empty
        remaining = state.get("account_quota_remaining")
        if isinstance(remaining, int) and remaining <= 1:
            return empty

    is_leader = False
    with _sources_in_flight_lock:
        slot = _sources_in_flight_slots.get(account_key)
        if slot is None:
            slot = _InFlightWatchmodeSlot()
            _sources_in_flight_slots[account_key] = slot
            is_leader = True

    if not is_leader:
        slot.event.wait(timeout=settings["timeout"] + 2.0)
        if isinstance(slot.outcome, dict):
            return copy.deepcopy(slot.outcome)
        return empty

    endpoint = "/sources/"
    url = f"{settings['base_url']}{endpoint}"
    headers = {"X-API-Key": settings["api_key"], "Accept": "application/json"}
    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=(min(3.5, settings["timeout"]), settings["timeout"]),
            verify=True,
        )
        with _state_lock:
            state = _refresh_account_state_locked(account_key)
            _record_response_headers_locked(
                state,
                getattr(response, "headers", None),
                quota_reset_seconds=settings["quota_reset_seconds"],
            )

        if response.status_code != 200:
            slot.outcome = empty
            return empty

        payload = response.json()
        if not isinstance(payload, list):
            slot.outcome = empty
            return empty

        by_id: dict[str, str] = {}
        by_name: dict[str, str] = {}
        for item in payload:
            if not isinstance(item, dict):
                continue
            logo_url = is_verified_image_url(
                item.get("logo_100px") or item.get("logo_url") or item.get("icon_url")
            )
            if not logo_url:
                continue
            sid = item.get("id")
            if isinstance(sid, int) and not isinstance(sid, bool) and sid > 0:
                by_id[str(sid)] = logo_url
            name = item.get("name")
            if isinstance(name, str) and name.strip():
                by_name[name.strip().lower()] = logo_url

        catalog = {"by_id": by_id, "by_name": by_name}
        try:
            upsert_cache_entry(
                cache_key=cache_key,
                endpoint=endpoint,
                query_params={},
                response_data=catalog,
                ttl_seconds=settings.get("sources_cache_ttl", 604800),
            )
        except (PyMongoError, AppError) as exc:
            logger.debug("Failed to cache Watchmode sources catalog", extra={"error_type": type(exc).__name__})

        slot.outcome = catalog
        return copy.deepcopy(catalog)
    except (requests.exceptions.RequestException, ValueError) as exc:
        logger.debug("Watchmode sources catalog request skipped", extra={"error_type": type(exc).__name__})
        slot.outcome = empty
        return empty
    finally:
        with _sources_in_flight_lock:
            if _sources_in_flight_slots.get(account_key) is slot:
                _sources_in_flight_slots.pop(account_key, None)
        slot.event.set()


def get_title_streaming_links(
    *,
    tmdb_id: Any,
    media_type: Any = "movie",
    country: str = "IN",
    expected_titles: list[str] | None = None,
    expected_year: int | None = None,
    metadata_loader: Any = None,
) -> dict[str, Any]:
    """
    Retrieve validated country-specific streaming offers and direct URLs from Watchmode.

    Never raises upstream failures directly so Watch Provider service can always fall back
    to TMDB availability and logos safely.
    """
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    validated_country = validate_country_code(country, field_name="country")

    settings = _get_watchmode_settings()
    if not settings["api_key"]:
        return {
            "enabled": False,
            "matched": False,
            "reason": "watchmode_unconfigured",
            "cache_hit": False,
            "offers": [],
            "last_updated": None,
            "quota_status": _build_public_status(_default_account_state(), configured=False),
        }

    fetch_outcome = _fetch_watchmode_title_sources(
        media_type=mtype,
        tmdb_id=tid,
        country=validated_country,
    )
    wm_data = fetch_outcome.get("data")
    quota_status = fetch_outcome.get("quota_status") or get_watchmode_status()

    if not fetch_outcome.get("ok") or not isinstance(wm_data, dict):
        return {
            "enabled": True,
            "matched": False,
            "reason": fetch_outcome.get("reason") or "upstream_error",
            "cache_hit": False,
            "offers": [],
            "last_updated": None,
            "quota_status": quota_status,
        }

    if (expected_titles is None and expected_year is None) and callable(metadata_loader):
        expected_titles, expected_year = metadata_loader()

    if not _validate_watchmode_match(
        wm_data,
        tmdb_id=tid,
        media_type=mtype,
        expected_titles=expected_titles,
        expected_year=expected_year,
    ):
        logger.warning(
            "Watchmode metadata failed title/year/type verification; falling back to TMDB",
            extra={"tmdb_id": tid, "media_type": mtype, "country": validated_country},
        )
        return {
            "enabled": True,
            "matched": False,
            "reason": "metadata_mismatch",
            "cache_hit": bool(fetch_outcome.get("cache_hit", False)),
            "offers": [],
            "last_updated": wm_data.get("fetched_at"),
            "quota_status": quota_status,
        }

    raw_sources = wm_data.get("sources", [])
    needs_catalog = any(
        isinstance(s, dict)
        and not is_verified_image_url(s.get("logo_100px") or s.get("logo_url") or s.get("icon_url"))
        for s in raw_sources
    )
    logo_catalog = _fetch_watchmode_source_logos(settings) if needs_catalog else {"by_id": {}, "by_name": {}}

    normalized_offers: list[dict[str, Any]] = []
    for raw_source in raw_sources:
        if not isinstance(raw_source, dict):
            continue
        source_region = str(raw_source.get("region") or "").strip().upper()
        if source_region and source_region != validated_country:
            continue

        raw_type = str(raw_source.get("type") or "").strip().lower()
        category = _WATCHMODE_TYPE_MAP.get(raw_type)
        provider_name = raw_source.get("name")
        if not category or not isinstance(provider_name, str) or not provider_name.strip():
            continue

        cleaned_name = provider_name.strip()
        source_id = raw_source.get("source_id")
        direct_url = is_verified_direct_provider_url(raw_source.get("web_url"))
        ios_url = is_valid_app_deep_link(raw_source.get("ios_url"))
        android_url = is_valid_app_deep_link(raw_source.get("android_url"))

        inline_logo = is_verified_image_url(
            raw_source.get("logo_100px") or raw_source.get("logo_url") or raw_source.get("icon_url")
        )
        catalog_logo = None
        if not inline_logo:
            if isinstance(source_id, int) and not isinstance(source_id, bool):
                catalog_logo = is_verified_image_url(logo_catalog["by_id"].get(str(source_id)))
            if not catalog_logo:
                catalog_logo = is_verified_image_url(logo_catalog["by_name"].get(cleaned_name.lower()))

        resolved_logo = inline_logo or catalog_logo

        normalized_offers.append(
            {
                "source_id": source_id,
                "provider_name": cleaned_name,
                "category": category,
                "country": validated_country,
                "destination_url": direct_url,
                "ios_url": ios_url,
                "android_url": android_url,
                "logo_url": resolved_logo,
                "logo_source": "watchmode" if resolved_logo else None,
                "source": "watchmode",
            }
        )

    return {
        "enabled": True,
        "matched": True,
        "reason": None if normalized_offers else "no_watchmode_offers",
        "cache_hit": bool(fetch_outcome.get("cache_hit", False)),
        "watchmode_id": wm_data.get("watchmode_id"),
        "offers": normalized_offers,
        "last_updated": wm_data.get("fetched_at"),
        "quota_status": quota_status,
    }
