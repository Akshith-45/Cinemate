"""Public movie and TV catalog endpoints backed by the TMDB service layer."""

from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware import optional_auth
from app.services import (
    relationship_service,
    search_intelligence_service,
    tmdb_service,
    watch_provider_service,
)
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.release_eligibility import filter_released_items
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators

movie_bp = Blueprint("movies", __name__, url_prefix="/api/movies")
tv_bp = Blueprint("tv", __name__, url_prefix="/api/tv")
people_bp = Blueprint("people", __name__, url_prefix="/api/people")
catalog_bp = Blueprint("catalog", __name__, url_prefix="/api/catalog")


def _movies_rate_limit():
    return rate_limit(
        "movies_public",
        max_requests_config="MOVIES_RATE_LIMIT_MAX",
        window_config="MOVIES_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


def _validate_query_params(allowed_keys: set[str]) -> None:
    """Reject NoSQL operator keys and unexpected query parameters."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")

    unexpected = sorted(set(raw_args.keys()) - allowed_keys)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )


def _resolve_language() -> str:
    explicit = request.args.get("language")
    if explicit is not None and explicit.strip():
        return explicit.strip()

    user = getattr(g, "current_user", None)
    if isinstance(user, dict):
        pref = str(user.get("preferred_language", "")).strip()
        if pref:
            return pref

    return str(current_app.config.get("TMDB_DEFAULT_LANGUAGE", "en-US"))


def _resolve_region() -> str:
    explicit = request.args.get("region")
    if explicit is not None and explicit.strip():
        return explicit.strip()

    user = getattr(g, "current_user", None)
    if isinstance(user, dict):
        pref = str(user.get("preferred_country", "")).strip()
        if pref:
            return pref

    return str(current_app.config.get("TMDB_DEFAULT_REGION", "US"))


def _parse_optional_float(raw: str | None, field_name: str) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be a valid number."},
        ) from exc


def _parse_optional_int(raw: str | None, field_name: str) -> int | None:
    if raw is None or not raw.strip():
        return None
    stripped = raw.strip()
    if not stripped.lstrip("+-").isdigit():
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be an integer."},
        )
    return int(stripped)


@movie_bp.get("/search")
@optional_auth
@_movies_rate_limit()
def search_movies_route():
    """GET /api/movies/search - Search movies via TMDB."""
    _validate_query_params({"query", "page", "year", "language", "region"})
    data = tmdb_service.search_movies(
        query=request.args.get("query"),
        page=request.args.get("page"),
        year=request.args.get("year"),
        language=_resolve_language(),
        region=_resolve_region(),
    )
    return success_response(data=data, message="Movie search results retrieved.")


@movie_bp.get("/search/intelligent")
@optional_auth
@_movies_rate_limit()
def intelligent_search_movies_route():
    """GET /api/movies/search/intelligent - Franchise-aware and intent-aware movie/TV search."""
    _validate_query_params(
        {
            "query",
            "page",
            "year",
            "language",
            "region",
            "media_type",
            "with_original_language",
        }
    )
    data = search_intelligence_service.intelligent_search_movies(
        query=request.args.get("query"),
        page=request.args.get("page"),
        year=request.args.get("year"),
        language=_resolve_language(),
        region=_resolve_region(),
        media_type=request.args.get("media_type", "movie"),
        with_original_language=request.args.get("with_original_language"),
    )
    return success_response(data=data, message="Intelligent search results retrieved.")


@movie_bp.get("/search/tv")
@optional_auth
@_movies_rate_limit()
def search_tv_route():
    """GET /api/movies/search/tv - Search TV shows via TMDB."""
    _validate_query_params({"query", "page", "year", "first_air_date_year", "language"})
    year_param = request.args.get("first_air_date_year") or request.args.get("year")
    data = tmdb_service.search_tv(
        query=request.args.get("query"),
        page=request.args.get("page"),
        first_air_date_year=year_param,
        language=_resolve_language(),
    )
    return success_response(data=data, message="TV search results retrieved.")


@movie_bp.get("/search/multi")
@optional_auth
@_movies_rate_limit()
def search_multi_route():
    """GET /api/movies/search/multi - Multi-search movies, TV shows, and people."""
    _validate_query_params({"query", "page", "language", "region"})
    data = tmdb_service.search_multi(
        query=request.args.get("query"),
        page=request.args.get("page"),
        language=_resolve_language(),
        region=_resolve_region(),
    )
    return success_response(data=data, message="Multi-search results retrieved.")


@movie_bp.get("/trending")
@optional_auth
@_movies_rate_limit()
def trending_route():
    """GET /api/movies/trending - Retrieve trending movies/TV."""
    _validate_query_params({"media_type", "time_window", "page", "language"})
    data = tmdb_service.get_trending(
        media_type=request.args.get("media_type", "movie"),
        time_window=request.args.get("time_window", "day"),
        page=request.args.get("page"),
        language=_resolve_language(),
    )
    return success_response(data=data, message="Trending media retrieved.")


@movie_bp.get("/popular")
@optional_auth
@_movies_rate_limit()
def popular_movies_route():
    """GET /api/movies/popular - Retrieve popular movies."""
    _validate_query_params({"page", "language", "region"})
    data = tmdb_service.get_popular_movies(
        page=request.args.get("page"),
        language=_resolve_language(),
        region=_resolve_region(),
    )
    return success_response(data=data, message="Popular movies retrieved.")


@movie_bp.get("/upcoming")
@optional_auth
@_movies_rate_limit()
def upcoming_movies_route():
    """GET /api/movies/upcoming - Retrieve upcoming movies."""
    _validate_query_params({"page", "language", "region"})
    data = tmdb_service.get_upcoming_movies(
        page=request.args.get("page"),
        language=_resolve_language(),
        region=_resolve_region(),
    )
    return success_response(data=data, message="Upcoming movies retrieved.")


@movie_bp.get("/now-playing")
@optional_auth
@_movies_rate_limit()
def now_playing_movies_route():
    """GET /api/movies/now-playing - Retrieve movies currently in theatres."""
    _validate_query_params({"page", "language", "region"})
    data = tmdb_service.get_now_playing_movies(
        page=request.args.get("page"),
        language=_resolve_language(),
        region=_resolve_region(),
    )
    return success_response(data=data, message="Now playing movies retrieved.")


@movie_bp.get("/curated")
@catalog_bp.get("/curated")
@optional_auth
@_movies_rate_limit()
def curated_catalog_route():
    """GET /api/movies/curated - Retrieve Editor's Picks & Talk of the Town."""
    from app.services import admin_service

    featured = admin_service.get_featured_catalog()
    return success_response(data=featured, message="Curated catalog retrieved.")


@movie_bp.get("/theatrical-spotlight")
@catalog_bp.get("/theatrical-spotlight")
@optional_auth
@_movies_rate_limit()
def theatrical_spotlight_route():
    """GET /api/catalog/theatrical-spotlight - Retrieve verified currently-playing theatrical spotlight."""
    _validate_query_params({"region", "language"})
    region = str(request.args.get("region") or "IN").strip().upper() or "IN"
    from app.services import recommendation_service

    data = recommendation_service.get_theatrical_spotlight(
        region=region,
        language=_resolve_language(),
    )
    return success_response(data=data, message="Theatrical spotlight retrieved.")


@catalog_bp.get("/intelligent-similar")
@optional_auth
@_movies_rate_limit()
def intelligent_similar_catalog_route():
    """GET /api/catalog/intelligent-similar - Categorized movie/TV relationships."""
    _validate_query_params({"tmdb_id", "media_type", "language", "limit"})
    tmdb_id = request.args.get("tmdb_id")
    media_type = request.args.get("media_type", "movie")
    raw_limit = _parse_optional_int(request.args.get("limit"), "limit")
    limit = max(1, min(16, raw_limit)) if raw_limit is not None else 8
    user_id = getattr(g, "current_user_id", None)
    data = relationship_service.get_intelligent_similar_movies(
        tmdb_id,
        media_type,
        user_id=user_id,
        language=_resolve_language(),
        per_section_limit=limit,
    )
    return success_response(data=data, message="Intelligent relationships retrieved.")


@movie_bp.get("/<movie_id>/intelligent-similar")
@optional_auth
@_movies_rate_limit()
def intelligent_similar_movie_route(movie_id: str):
    """GET /api/movies/<movie_id>/intelligent-similar - Categorized, explained movie relationships."""
    _validate_query_params({"language", "limit"})
    raw_limit = _parse_optional_int(request.args.get("limit"), "limit")
    limit = max(1, min(16, raw_limit)) if raw_limit is not None else 8
    user_id = getattr(g, "current_user_id", None)
    data = relationship_service.get_intelligent_similar_movies(
        movie_id,
        "movie",
        user_id=user_id,
        language=_resolve_language(),
        per_section_limit=limit,
    )
    return success_response(data=data, message="Intelligent movie relationships retrieved.")


@tv_bp.get("/<tv_id>/intelligent-similar")
@optional_auth
@_movies_rate_limit()
def intelligent_similar_tv_route(tv_id: str):
    """GET /api/tv/<tv_id>/intelligent-similar - Categorized, explained TV relationships."""
    _validate_query_params({"language", "limit"})
    raw_limit = _parse_optional_int(request.args.get("limit"), "limit")
    limit = max(1, min(16, raw_limit)) if raw_limit is not None else 8
    user_id = getattr(g, "current_user_id", None)
    data = relationship_service.get_intelligent_similar_movies(
        tv_id,
        "tv",
        user_id=user_id,
        language=_resolve_language(),
        per_section_limit=limit,
    )
    return success_response(data=data, message="Intelligent TV relationships retrieved.")


@movie_bp.get("/discover")
@optional_auth
@_movies_rate_limit()
def discover_movies_route():
    """GET /api/movies/discover - Discover movies with validated filters and sorting."""
    _validate_query_params(
        {
            "page",
            "sort_by",
            "year",
            "genre_ids",
            "language",
            "with_original_language",
            "region",
            "min_vote_average",
            "min_vote_count",
        }
    )
    data = tmdb_service.discover_movies(
        page=request.args.get("page"),
        sort_by=request.args.get("sort_by"),
        year=request.args.get("year"),
        genre_ids=request.args.get("genre_ids"),
        language=_resolve_language(),
        with_original_language=request.args.get("with_original_language"),
        region=_resolve_region(),
        min_vote_average=_parse_optional_float(
            request.args.get("min_vote_average"), "min_vote_average"
        ),
        min_vote_count=_parse_optional_int(
            request.args.get("min_vote_count"), "min_vote_count"
        ),
    )
    return success_response(data=data, message="Discovered movies retrieved.")


@movie_bp.get("/genres")
@optional_auth
@_movies_rate_limit()
def movie_genres_route():
    """GET /api/movies/genres - Retrieve official TMDB movie genre list."""
    _validate_query_params({"language"})
    data = tmdb_service.get_movie_genres(language=_resolve_language())
    return success_response(data=data, message="Movie genres retrieved.")


@movie_bp.get("/genres/tv")
@optional_auth
@_movies_rate_limit()
def tv_genres_route():
    """GET /api/movies/genres/tv - Retrieve official TMDB TV genre list."""
    _validate_query_params({"language"})
    data = tmdb_service.get_tv_genres(language=_resolve_language())
    return success_response(data=data, message="TV genres retrieved.")


@movie_bp.get("/watch-providers/status")
@optional_auth
@_movies_rate_limit()
def watch_providers_status_route():
    """GET /api/movies/watch-providers/status - Secret-free Watchmode/TMDB quota and fallback diagnostics."""
    _validate_query_params(set())
    data = watch_provider_service.get_watch_providers_debug_status()
    return success_response(data=data, message="Watch provider source status retrieved.")


@movie_bp.get("/<tmdb_id>")
@optional_auth
@_movies_rate_limit()
def movie_details_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id> - Retrieve full movie details."""
    _validate_query_params({"language", "append_to_response"})
    data = tmdb_service.get_movie_details(
        tmdb_id,
        language=_resolve_language(),
        append_to_response=request.args.get("append_to_response"),
    )
    return success_response(data=data, message="Movie details retrieved.")


@movie_bp.get("/<tmdb_id>/credits")
@optional_auth
@_movies_rate_limit()
def movie_credits_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/credits - Retrieve cast and crew credits."""
    _validate_query_params({"language"})
    data = tmdb_service.get_movie_credits(tmdb_id, language=_resolve_language())
    return success_response(data=data, message="Movie credits retrieved.")


@movie_bp.get("/<tmdb_id>/videos")
@optional_auth
@_movies_rate_limit()
def movie_videos_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/videos - Retrieve movie trailers and videos."""
    _validate_query_params({"language"})
    data = tmdb_service.get_movie_videos(tmdb_id, language=_resolve_language())
    return success_response(data=data, message="Movie videos retrieved.")


@movie_bp.get("/<tmdb_id>/similar")
@optional_auth
@_movies_rate_limit()
def similar_movies_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/similar - Retrieve similar movies."""
    _validate_query_params({"page", "language"})
    data = tmdb_service.get_similar_movies(
        tmdb_id,
        page=request.args.get("page"),
        language=_resolve_language(),
    )
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        data = {**data, "results": filter_released_items(data["results"])}
    return success_response(data=data, message="Similar movies retrieved.")


@movie_bp.get("/<tmdb_id>/recommendations")
@optional_auth
@_movies_rate_limit()
def movie_recommendations_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/recommendations - Retrieve TMDB movie recommendations."""
    _validate_query_params({"page", "language"})
    data = tmdb_service.get_movie_recommendations(
        tmdb_id,
        page=request.args.get("page"),
        language=_resolve_language(),
    )
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        data = {**data, "results": filter_released_items(data["results"])}
    return success_response(data=data, message="Movie recommendations retrieved.")


def _resolve_watch_country() -> str:
    if "country" in request.args:
        return request.args.get("country", "")
    if "region" in request.args:
        return request.args.get("region", "")

    user = getattr(g, "current_user", None)
    if isinstance(user, dict):
        pref = str(user.get("preferred_country", "")).strip()
        if pref:
            return pref

    return str(current_app.config.get("WATCH_PROVIDERS_DEFAULT_COUNTRY", "IN"))


@movie_bp.get("/<tmdb_id>/watch-providers")
@optional_auth
@_movies_rate_limit()
def movie_watch_providers_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/watch-providers - Retrieve normalized movie streaming providers."""
    _validate_query_params({"country", "region"})
    data = watch_provider_service.get_movie_watch_providers(
        tmdb_id,
        country=_resolve_watch_country(),
    )
    return success_response(data=data, message="Movie watch providers retrieved.")


@tv_bp.get("/discover")
@optional_auth
@_movies_rate_limit()
def discover_tv_route():
    """GET /api/tv/discover - Discover TV shows with validated genre, year, and sort filters."""
    _validate_query_params(
        {"page", "sort_by", "year", "genre_ids", "language", "with_original_language", "min_vote_average"}
    )
    data = tmdb_service.discover_tv(
        page=request.args.get("page"),
        sort_by=request.args.get("sort_by"),
        year=request.args.get("year"),
        genre_ids=request.args.get("genre_ids"),
        language=_resolve_language(),
        with_original_language=request.args.get("with_original_language"),
        min_vote_average=_parse_optional_float(
            request.args.get("min_vote_average"), "min_vote_average"
        ),
    )
    return success_response(data=data, message="Discovered TV shows retrieved.")


@tv_bp.get("/<tmdb_id>")
@optional_auth
@_movies_rate_limit()
def tv_details_route(tmdb_id: str):
    """GET /api/tv/<tmdb_id> - Retrieve full TV series details."""
    _validate_query_params({"language", "append_to_response"})
    data = tmdb_service.get_tv_details(
        tmdb_id,
        language=_resolve_language(),
        append_to_response=request.args.get("append_to_response"),
    )
    return success_response(data=data, message="TV details retrieved.")


@tv_bp.get("/<tmdb_id>/seasons/<season_number>")
@optional_auth
@_movies_rate_limit()
def tv_season_details_route(tmdb_id: str, season_number: str):
    """GET /api/tv/<tmdb_id>/seasons/<season_number> - Retrieve TV season and episodes."""
    _validate_query_params({"language"})
    data = tmdb_service.get_tv_season_details(
        tmdb_id,
        season_number,
        language=_resolve_language(),
    )
    return success_response(data=data, message="TV season details retrieved.")


@tv_bp.get("/<tmdb_id>/watch-providers")
@optional_auth
@_movies_rate_limit()
def tv_watch_providers_route(tmdb_id: str):
    """GET /api/tv/<tmdb_id>/watch-providers - Retrieve normalized TV streaming providers."""
    _validate_query_params({"country", "region"})
    data = watch_provider_service.get_tv_watch_providers(
        tmdb_id,
        country=_resolve_watch_country(),
    )
    return success_response(data=data, message="TV watch providers retrieved.")


@people_bp.get("/search")
@optional_auth
@_movies_rate_limit()
def search_people_route():
    """GET /api/people/search - Search actors and directors via TMDB."""
    _validate_query_params({"q", "query", "page", "language"})
    query = request.args.get("query") or request.args.get("q")
    data = tmdb_service.search_people(
        query,
        page=request.args.get("page"),
        language=_resolve_language(),
    )
    return success_response(data=data, message="People search results retrieved.")


@people_bp.get("/<person_id>")
@optional_auth
@_movies_rate_limit()
def person_details_route(person_id: str):
    """GET /api/people/<person_id> - Retrieve actor/director biography and separated credits."""
    _validate_query_params({"language"})
    raw = tmdb_service.get_person_details(person_id, language=_resolve_language())
    combined = raw.get("combined_credits") or {}
    cast_raw = combined.get("cast") or []
    crew_raw = combined.get("crew") or []

    def _dedup_credits(entries: list[dict], *, require_director: bool = False) -> list[dict]:
        seen: set[tuple[str, int]] = set()
        cleaned: list[dict] = []
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            if require_director:
                job = str(entry.get("job") or "").strip().lower()
                dept = str(entry.get("department") or "").strip().lower()
                if job != "director" or (dept and dept != "directing"):
                    continue
            mtype = "tv" if entry.get("media_type") == "tv" else "movie"
            key = (mtype, int(entry["id"]))
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(entry)
        cleaned.sort(key=lambda it: float(it.get("popularity") or 0.0), reverse=True)
        return cleaned

    acting_credits = _dedup_credits(cast_raw, require_director=False)
    directing_credits = _dedup_credits(crew_raw, require_director=True)
    from datetime import date

    today_iso = date.today().isoformat()
    all_unique = {
        ("tv" if c.get("media_type") == "tv" else "movie", int(c["id"])): c
        for c in [*acting_credits, *directing_credits]
    }
    upcoming_projects = [
        c
        for c in all_unique.values()
        if str(c.get("release_date") or c.get("first_air_date") or "").strip()[:10] > today_iso
    ]
    upcoming_projects.sort(
        key=lambda it: str(it.get("release_date") or it.get("first_air_date") or "9999-12-31")
    )
    known_for = sorted(
        list(all_unique.values()),
        key=lambda it: float(it.get("popularity") or 0.0),
        reverse=True,
    )[:12]

    person_payload = {
        k: v for k, v in raw.items() if k != "combined_credits"
    }
    person_payload["acting_credits"] = acting_credits
    person_payload["directing_credits"] = directing_credits
    person_payload["upcoming_projects"] = upcoming_projects
    person_payload["known_for"] = known_for

    return success_response(data=person_payload, message="Person details retrieved.")
