"""Authenticated user movie/TV activity tracking API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth, require_auth
from app.services import activity_service, tv_progress_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import parse_optional_int, validate_json_body, validate_query_params

activity_bp = Blueprint("activity", __name__, url_prefix="/api/activity")


def _activity_rate_limit():
    return rate_limit(
        "activity_user",
        max_requests_config="ACTIVITY_RATE_LIMIT_MAX",
        window_config="ACTIVITY_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


def _validate_query_params(allowed_keys: set[str]) -> None:
    validate_query_params(dict(request.args), allowed_keys)


def _resolve_media_type_from_request() -> str:
    _validate_query_params({"media_type"})
    body_media_type = None
    if request.data and request.data.strip():
        payload = validate_json_body(request, allowed_fields={"media_type"})
        body_media_type = payload.get("media_type")

    resolved = body_media_type if body_media_type is not None else request.args.get("media_type")
    return resolved if resolved is not None else "movie"


_parse_optional_int = parse_optional_int


@activity_bp.get("/movies/<tmdb_id>")
@require_auth
@_activity_rate_limit()
def get_media_activity_route(tmdb_id: str):
    """GET /api/activity/movies/<tmdb_id> - Get authenticated user's interaction state."""
    _validate_query_params({"media_type"})
    media_type = request.args.get("media_type") or "movie"
    state = activity_service.get_media_activity(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Media activity retrieved.")


@activity_bp.put("/movies/<tmdb_id>/watched")
@require_auth
@_activity_rate_limit()
def mark_watched_route(tmdb_id: str):
    """PUT /api/activity/movies/<tmdb_id>/watched - Mark movie or TV item as watched."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.mark_watched(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Marked as watched.")


@activity_bp.delete("/movies/<tmdb_id>/watched")
@require_auth
@_activity_rate_limit()
def remove_watched_route(tmdb_id: str):
    """DELETE /api/activity/movies/<tmdb_id>/watched - Clear active watched state."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.remove_watched(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Watched status removed.")


@activity_bp.post("/movies/<tmdb_id>/rewatch")
@require_auth
@_activity_rate_limit()
def rewatch_media_route(tmdb_id: str):
    """POST /api/activity/movies/<tmdb_id>/rewatch - Increment watch count on rewatch."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.rewatch_media(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Rewatch recorded.")


@activity_bp.put("/movies/<tmdb_id>/watchlist")
@require_auth
@_activity_rate_limit()
def add_to_watchlist_route(tmdb_id: str):
    """PUT /api/activity/movies/<tmdb_id>/watchlist - Add item to user watchlist."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.add_to_watchlist(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Added to watchlist.")


@activity_bp.delete("/movies/<tmdb_id>/watchlist")
@require_auth
@_activity_rate_limit()
def remove_from_watchlist_route(tmdb_id: str):
    """DELETE /api/activity/movies/<tmdb_id>/watchlist - Remove item from user watchlist."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.remove_from_watchlist(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Removed from watchlist.")


@activity_bp.put("/movies/<tmdb_id>/like")
@require_auth
@_activity_rate_limit()
def like_media_route(tmdb_id: str):
    """PUT /api/activity/movies/<tmdb_id>/like - Like movie or TV item."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.like_media(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Media liked.")


@activity_bp.delete("/movies/<tmdb_id>/like")
@require_auth
@_activity_rate_limit()
def unlike_media_route(tmdb_id: str):
    """DELETE /api/activity/movies/<tmdb_id>/like - Remove like on movie or TV item."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.unlike_media(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Like removed.")


@activity_bp.put("/movies/<tmdb_id>/rating")
@require_auth
@_activity_rate_limit()
def rate_media_route(tmdb_id: str):
    """PUT /api/activity/movies/<tmdb_id>/rating - Rate movie or TV item (0.5-10.0)."""
    _validate_query_params({"media_type"})
    payload = validate_json_body(
        request,
        required_fields={"rating"},
        allowed_fields={"rating", "media_type"},
    )
    media_type = payload.get("media_type") or request.args.get("media_type") or "movie"
    state = activity_service.rate_media(
        g.current_user_id,
        tmdb_id,
        media_type,
        payload["rating"],
    )
    return success_response(data={"activity": state}, message="Rating saved.")


@activity_bp.delete("/movies/<tmdb_id>/rating")
@require_auth
@_activity_rate_limit()
def remove_rating_route(tmdb_id: str):
    """DELETE /api/activity/movies/<tmdb_id>/rating - Clear rating on movie or TV item."""
    media_type = _resolve_media_type_from_request()
    state = activity_service.remove_rating(g.current_user_id, tmdb_id, media_type)
    return success_response(data={"activity": state}, message="Rating removed.")


@activity_bp.get("/history")
@require_auth
@_activity_rate_limit()
def get_watch_history_route():
    """GET /api/activity/history - Paginated watch history for authenticated user."""
    _validate_query_params({"media_type", "page", "limit", "skip"})
    filters: dict[str, object] = {}
    if request.args.get("media_type"):
        filters["media_type"] = request.args.get("media_type")
    for key in ("page", "limit", "skip"):
        parsed = _parse_optional_int(request.args.get(key), key)
        if parsed is not None:
            filters[key] = parsed

    result = activity_service.get_watch_history(g.current_user_id, filters or None)
    return success_response(data=result, message="Watch history retrieved.")


@activity_bp.get("/watchlist")
@require_auth
@_activity_rate_limit()
def get_watchlist_route():
    """GET /api/activity/watchlist - Paginated watchlist for authenticated user."""
    _validate_query_params({"media_type", "page", "limit", "skip"})
    filters: dict[str, object] = {}
    if request.args.get("media_type"):
        filters["media_type"] = request.args.get("media_type")
    for key in ("page", "limit", "skip"):
        parsed = _parse_optional_int(request.args.get(key), key)
        if parsed is not None:
            filters[key] = parsed

    result = activity_service.get_watchlist(g.current_user_id, filters or None)
    return success_response(data=result, message="Watchlist retrieved.")


@activity_bp.get("/users/<user_id>")
@optional_auth
@_activity_rate_limit()
def get_user_profile_activity_route(user_id: str):
    """GET /api/activity/users/<user_id> - Privacy-checked profile activity tabs."""
    _validate_query_params({"category", "media_type", "search", "page", "limit"})
    result = activity_service.get_profile_activity(
        user_id,
        viewer_id=getattr(g, "current_user_id", None),
        category=request.args.get("category") or "watched",
        media_type=request.args.get("media_type") or None,
        search=request.args.get("search") or None,
        page=_parse_optional_int(request.args.get("page"), "page") or 1,
        limit=_parse_optional_int(request.args.get("limit"), "limit") or 12,
    )
    return success_response(data=result, message="Profile activity retrieved.")


@activity_bp.get("/tv/<tmdb_id>/progress")
@require_auth
@_activity_rate_limit()
def get_tv_progress_route(tmdb_id: str):
    """GET /api/activity/tv/<tmdb_id>/progress - Episode/season/show progress for a TV series."""
    _validate_query_params(set())
    data = tv_progress_service.get_tv_show_progress(g.current_user_id, tmdb_id)
    return success_response(data={"progress": data}, message="TV progress retrieved.")


@activity_bp.put("/tv/<tmdb_id>/seasons/<season_number>/episodes/<episode_number>/watched")
@require_auth
@_activity_rate_limit()
def mark_tv_episode_watched_route(tmdb_id: str, season_number: str, episode_number: str):
    """PUT /api/activity/tv/<tmdb_id>/seasons/<season_number>/episodes/<episode_number>/watched."""
    _validate_query_params(set())
    rewatch = False
    if request.data and request.data.strip():
        payload = validate_json_body(request, allowed_fields={"rewatch"})
        rewatch = bool(payload.get("rewatch", False))
    data = tv_progress_service.mark_episode_watched(
        g.current_user_id,
        tmdb_id,
        season_number,
        episode_number,
        rewatch=rewatch,
    )
    return success_response(data=data, message="Episode marked as watched.")


@activity_bp.delete("/tv/<tmdb_id>/seasons/<season_number>/episodes/<episode_number>/watched")
@require_auth
@_activity_rate_limit()
def unmark_tv_episode_watched_route(tmdb_id: str, season_number: str, episode_number: str):
    """DELETE /api/activity/tv/<tmdb_id>/seasons/<season_number>/episodes/<episode_number>/watched."""
    _validate_query_params(set())
    data = tv_progress_service.unmark_episode_watched(
        g.current_user_id,
        tmdb_id,
        season_number,
        episode_number,
    )
    return success_response(data=data, message="Episode watched status removed.")


@activity_bp.get("/tv/continue-watching")
@require_auth
@_activity_rate_limit()
def get_continue_watching_route():
    """GET /api/activity/tv/continue-watching - In-progress TV shows with next unwatched episode."""
    _validate_query_params({"limit"})
    limit = _parse_optional_int(request.args.get("limit"), "limit") or 12
    data = tv_progress_service.get_continue_watching(g.current_user_id, limit=limit)
    return success_response(data=data, message="Continue watching retrieved.")
