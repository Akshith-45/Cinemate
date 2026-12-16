"""User movie/TV activity tracking services (watched, watchlist, likes, ratings, history)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from flask import current_app, has_app_context
from pymongo.errors import PyMongoError

from app.models import (
    delete_user_movie_state,
    get_cached_response,
    get_user_movie_state,
    list_user_movie_states,
    record_activity_event,
    upsert_user_movie_state,
)
from app.models.user_model import utc_now
from app.services import tmdb_service
from app.utils.errors import AppError, ValidationError
from app.utils.validators import (
    check_no_nosql_operators,
    validate_media_type,
    validate_movie_snapshot,
    validate_number_range,
    validate_object_id,
    validate_rating,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

_LIST_FILTER_ALLOWED_KEYS: frozenset[str] = frozenset({"media_type", "limit", "skip", "page"})


def _normalize_identity(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> tuple[str, int, str]:
    uid = str(
        validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    )
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    return uid, tid, mtype


def _empty_media_state(user_id: str, tmdb_id: int, media_type: str) -> dict[str, Any]:
    return {
        "id": None,
        "user_id": user_id,
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "watched": False,
        "watch_count": 0,
        "first_watched_at": None,
        "last_watched_at": None,
        "in_watchlist": False,
        "watchlist_added_at": None,
        "liked": False,
        "liked_at": None,
        "rating": None,
        "rated_at": None,
        "movie_snapshot": {},
        "created_at": None,
        "updated_at": None,
    }


def _extract_release_year(raw_date: Any) -> int | None:
    if not isinstance(raw_date, str):
        return None
    prefix = raw_date.strip()[:4]
    if len(prefix) == 4 and prefix.isdigit():
        year = int(prefix)
        if 1888 <= year <= 2100:
            return year
    return None


def _build_snapshot_from_tmdb_payload(payload: dict[str, Any], media_type: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}

    raw_title = (
        payload.get("title") or payload.get("original_title")
        if media_type == "movie"
        else payload.get("name") or payload.get("original_name")
    )
    raw_date = payload.get("release_date") if media_type == "movie" else payload.get("first_air_date")

    genre_ids: list[int] = []
    if isinstance(payload.get("genre_ids"), list):
        genre_ids = [
            gid for gid in payload["genre_ids"] if isinstance(gid, int) and not isinstance(gid, bool) and gid > 0
        ]
    elif isinstance(payload.get("genres"), list):
        genre_ids = [
            g["id"]
            for g in payload["genres"]
            if isinstance(g, dict) and isinstance(g.get("id"), int) and not isinstance(g.get("id"), bool) and g["id"] > 0
        ]

    candidate: dict[str, Any] = {}
    if isinstance(raw_title, str) and raw_title.strip():
        candidate["title"] = raw_title.strip()
    release_year = _extract_release_year(raw_date)
    if release_year is not None:
        candidate["release_year"] = release_year
    poster_path = payload.get("poster_path")
    if isinstance(poster_path, str) and poster_path.strip():
        candidate["poster_path"] = poster_path.strip()
    if genre_ids:
        candidate["genre_ids"] = genre_ids

    if not candidate:
        return {}
    return validate_movie_snapshot(candidate)


def _load_tmdb_details_if_available(tmdb_id: int, media_type: str) -> dict[str, Any] | None:
    """Return cached or live TMDB details dict when available without breaking offline tests."""
    default_language = (
        str(current_app.config.get("TMDB_DEFAULT_LANGUAGE", "en-US")).strip() or "en-US"
        if has_app_context()
        else "en-US"
    )
    endpoint = f"/{media_type}/{tmdb_id}"
    cache_key = tmdb_service.build_cache_key(endpoint, {"language": default_language})
    try:
        cached = get_cached_response(cache_key)
        if cached and isinstance(cached.get("response_data"), dict):
            return cached["response_data"]
        if not has_app_context() or not str(current_app.config.get("TMDB_ACCESS_TOKEN", "")).strip():
            return None
        details = (
            tmdb_service.get_movie_details(tmdb_id, language=default_language)
            if media_type == "movie"
            else tmdb_service.get_tv_details(tmdb_id, language=default_language)
        )
        return details if isinstance(details, dict) else None
    except (AppError, PyMongoError) as exc:
        logger.warning(
            "Unable to load TMDB details for activity check",
            extra={"tmdb_id": tmdb_id, "media_type": media_type, "error_type": type(exc).__name__},
        )
        return None


def ensure_title_released_for_engagement(tmdb_id: int, media_type: str) -> None:
    """Block watched/rewatch/review actions for unreleased upcoming titles."""
    details = _load_tmdb_details_if_available(tmdb_id, media_type)
    if not isinstance(details, dict):
        return
    raw_date = details.get("release_date") if media_type == "movie" else details.get("first_air_date")
    if isinstance(raw_date, str) and len(raw_date.strip()) >= 10:
        try:
            release_day = datetime.strptime(raw_date.strip()[:10], "%Y-%m-%d").date()
            if release_day > utc_now().date():
                raise ValidationError(
                    message="Upcoming titles cannot be marked as watched or reviewed before their release date.",
                    errors={"release_date": f"Releases on {release_day.isoformat()}."},
                )
            return
        except ValueError:
            pass

    status = str(details.get("status") or "").strip().lower()
    if status in {"planned", "in production", "post production", "rumored"}:
        raise ValidationError(
            message="Upcoming titles cannot be marked as watched or reviewed before their release date.",
            errors={"release_date": "This title has not been released yet."},
        )


def _resolve_snapshot_if_needed(
    existing_state: dict[str, Any] | None,
    tmdb_id: int,
    media_type: str,
) -> dict[str, Any] | None:
    """Reuse existing activity snapshot or MongoDB TMDB cache; fetch TMDB only when absent."""
    if existing_state and existing_state.get("movie_snapshot"):
        return None

    details = _load_tmdb_details_if_available(tmdb_id, media_type)
    if not details:
        return None
    try:
        snapshot = _build_snapshot_from_tmdb_payload(details, media_type)
        return snapshot or None
    except (AppError, PyMongoError) as exc:
        logger.warning(
            "Unable to fetch TMDB snapshot for activity state; continuing safely",
            extra={
                "media_type": media_type,
                "tmdb_id": tmdb_id,
                "error_type": type(exc).__name__,
            },
        )
        return None


def _rollback_state(
    existing_state: dict[str, Any] | None,
    user_id: str,
    tmdb_id: int,
    media_type: str,
) -> None:
    """Best-effort compensating rollback if event logging fails after state mutation."""
    try:
        if existing_state is None:
            delete_user_movie_state(user_id, tmdb_id, media_type)
        else:
            upsert_user_movie_state(
                user_id,
                tmdb_id,
                media_type,
                updates={
                    "watched": existing_state["watched"],
                    "watch_count": existing_state["watch_count"],
                    "first_watched_at": existing_state["first_watched_at"],
                    "last_watched_at": existing_state["last_watched_at"],
                    "in_watchlist": existing_state["in_watchlist"],
                    "watchlist_added_at": existing_state["watchlist_added_at"],
                    "liked": existing_state["liked"],
                    "liked_at": existing_state["liked_at"],
                    "rating": existing_state["rating"],
                    "rated_at": existing_state["rated_at"],
                    "movie_snapshot": existing_state.get("movie_snapshot") or {},
                },
            )
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.error(
            "Compensating rollback for user movie state failed",
            extra={"error_type": type(exc).__name__},
        )


def _persist_state_and_event(
    *,
    user_id: str,
    tmdb_id: int,
    media_type: str,
    existing_state: dict[str, Any] | None,
    updates: dict[str, Any],
    movie_snapshot: dict[str, Any] | None,
    event_type: str | None,
    event_value: Any = None,
    event_occurred_at: Any = None,
) -> dict[str, Any]:
    updated = upsert_user_movie_state(
        user_id,
        tmdb_id,
        media_type,
        updates=updates,
        movie_snapshot=movie_snapshot,
    )
    recorded_event_id: str | None = None
    if event_type is not None:
        try:
            ev = record_activity_event(
                user_id=user_id,
                tmdb_id=tmdb_id,
                media_type=media_type,
                event_type=event_type,
                value=event_value,
                occurred_at=event_occurred_at,
            )
            if isinstance(ev, dict) and ev.get("id"):
                recorded_event_id = str(ev["id"])
        except Exception:
            _rollback_state(existing_state, user_id, tmdb_id, media_type)
            raise

    # Synchronize adaptive behavioural taste profile incrementally
    try:
        from app.services import taste_profile_service

        taste_profile_service.apply_incremental_update(
            user_id,
            tmdb_id=tmdb_id,
            media_type=media_type,
            event_id=recorded_event_id,
        )
    except Exception as exc:
        logger.warning(
            "Incremental taste-profile update skipped after activity write",
            extra={"tmdb_id": tmdb_id, "media_type": media_type, "error_type": type(exc).__name__},
        )

    try:
        from app.services import wrapped_service

        wrapped_service.invalidate_user_wrapped_cache(user_id)
    except Exception:
        pass

    if event_type in {"watched", "rewatched"}:
        try:
            from app.services import achievement_service, challenge_service

            achievement_service.evaluate_user_achievements(
                user_id, categories={"watching", "genre", "filmmaker"}
            )
            challenge_service.evaluate_user_challenges(user_id)
        except Exception as exc:
            logger.warning(
                "Gamification evaluation skipped after watch event",
                extra={"error_type": type(exc).__name__},
            )

    return updated


def mark_watched(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Mark a movie or TV series as watched idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing and existing["watched"]:
        return existing

    ensure_title_released_for_engagement(tid, mtype)
    snapshot = _resolve_snapshot_if_needed(existing, tid, mtype)
    now = utc_now()
    first_watched_at = (
        existing["first_watched_at"]
        if existing and existing.get("first_watched_at") is not None
        else now
    )
    watch_count = existing["watch_count"] if existing and existing.get("watch_count", 0) > 0 else 1

    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "watched": True,
            "watch_count": watch_count,
            "first_watched_at": first_watched_at,
            "last_watched_at": now,
        },
        movie_snapshot=snapshot,
        event_type="watched",
        event_occurred_at=now,
    )


def remove_watched(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Clear active watched status while preserving historical watch timestamps and count."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing is None:
        return _empty_media_state(uid, tid, mtype)
    if not existing["watched"]:
        return existing

    result = upsert_user_movie_state(
        uid,
        tid,
        mtype,
        updates={"watched": False},
    )
    try:
        from app.services import taste_profile_service

        taste_profile_service.apply_incremental_update(
            uid,
            tmdb_id=tid,
            media_type=mtype,
        )
    except Exception as exc:
        logger.warning(
            "Incremental taste-profile update skipped after remove_watched",
            extra={"tmdb_id": tid, "media_type": mtype, "error_type": type(exc).__name__},
        )
    try:
        from app.services import wrapped_service

        wrapped_service.invalidate_user_wrapped_cache(uid)
    except Exception:
        pass
    return result


def rewatch_media(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Record a rewatch (or initial watch if unwatched) and increment watch_count."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    ensure_title_released_for_engagement(tid, mtype)
    existing = get_user_movie_state(uid, tid, mtype)
    snapshot = _resolve_snapshot_if_needed(existing, tid, mtype)
    now = utc_now()

    prev_count = existing.get("watch_count", 0) if existing else 0
    new_count = prev_count + 1
    first_watched_at = (
        existing["first_watched_at"]
        if existing and existing.get("first_watched_at") is not None
        else now
    )
    event_type = "rewatched" if prev_count >= 1 else "watched"

    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "watched": True,
            "watch_count": new_count,
            "first_watched_at": first_watched_at,
            "last_watched_at": now,
        },
        movie_snapshot=snapshot,
        event_type=event_type,
        event_value={"watch_count": new_count},
        event_occurred_at=now,
    )


def add_to_watchlist(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Add a movie or TV series to the user's watchlist idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing and existing["in_watchlist"]:
        return existing

    snapshot = _resolve_snapshot_if_needed(existing, tid, mtype)
    now = utc_now()
    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "in_watchlist": True,
            "watchlist_added_at": now,
        },
        movie_snapshot=snapshot,
        event_type="watchlist_added",
        event_occurred_at=now,
    )


def remove_from_watchlist(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Remove a movie or TV series from the user's watchlist idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing is None:
        return _empty_media_state(uid, tid, mtype)
    if not existing["in_watchlist"]:
        return existing

    now = utc_now()
    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "in_watchlist": False,
            "watchlist_added_at": None,
        },
        movie_snapshot=None,
        event_type="watchlist_removed",
        event_occurred_at=now,
    )


def like_media(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Mark a movie or TV series as liked idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing and existing["liked"]:
        return existing

    snapshot = _resolve_snapshot_if_needed(existing, tid, mtype)
    now = utc_now()
    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "liked": True,
            "liked_at": now,
        },
        movie_snapshot=snapshot,
        event_type="liked",
        event_occurred_at=now,
    )


def unlike_media(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Remove like status from a movie or TV series idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing is None:
        return _empty_media_state(uid, tid, mtype)
    if not existing["liked"]:
        return existing

    now = utc_now()
    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "liked": False,
            "liked_at": None,
        },
        movie_snapshot=None,
        event_type="unliked",
        event_occurred_at=now,
    )


def rate_media(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    rating: Any = None,
) -> dict[str, Any]:
    """Set or update a user's 0.5-10.0 rating on a movie or TV series."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    validated_rating = validate_rating(rating, allow_none=False)

    existing = get_user_movie_state(uid, tid, mtype)
    if existing and existing["rating"] == validated_rating:
        return existing

    ensure_title_released_for_engagement(tid, mtype)
    snapshot = _resolve_snapshot_if_needed(existing, tid, mtype)
    now = utc_now()
    return _persist_state_and_event(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        existing_state=existing,
        updates={
            "rating": validated_rating,
            "rated_at": now,
        },
        movie_snapshot=snapshot,
        event_type="rated",
        event_value={"rating": validated_rating},
        event_occurred_at=now,
    )


def remove_rating(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Clear a user's rating for a movie or TV series idempotently."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing is None:
        return _empty_media_state(uid, tid, mtype)
    if existing["rating"] is None:
        return existing

    return upsert_user_movie_state(
        uid,
        tid,
        mtype,
        updates={
            "rating": None,
            "rated_at": None,
        },
    )


def get_media_activity(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Return the user's current interaction state for a single media item."""
    uid, tid, mtype = _normalize_identity(user_id, tmdb_id, media_type)
    existing = get_user_movie_state(uid, tid, mtype)
    if existing is not None:
        return existing
    return _empty_media_state(uid, tid, mtype)


def _parse_list_filters(filters: dict[str, Any] | None) -> dict[str, Any]:
    if filters is None:
        return {"media_type": None, "limit": 50, "skip": 0}
    if not isinstance(filters, dict):
        raise ValidationError(errors={"filters": "filters must be a dictionary."})

    check_no_nosql_operators(filters, path="filters")
    unexpected = sorted(set(filters.keys()) - _LIST_FILTER_ALLOWED_KEYS)
    if unexpected:
        raise ValidationError(
            errors={key: "Unsupported filter parameter." for key in unexpected}
        )

    media_type = (
        validate_media_type(filters["media_type"], "media_type")
        if filters.get("media_type") is not None
        else None
    )
    limit = int(
        validate_number_range(
            filters.get("limit", 50),
            "limit",
            min_val=1,
            max_val=200,
            integer_only=True,
        )
    )

    if filters.get("skip") is not None:
        skip = int(
            validate_number_range(
                filters["skip"],
                "skip",
                min_val=0,
                max_val=100_000,
                integer_only=True,
            )
        )
    elif filters.get("page") is not None:
        page = int(
            validate_number_range(
                filters["page"],
                "page",
                min_val=1,
                max_val=500,
                integer_only=True,
            )
        )
        skip = (page - 1) * limit
    else:
        skip = 0

    return {"media_type": media_type, "limit": limit, "skip": skip}


def get_watch_history(
    user_id: Any,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """List a user's watched movies and TV shows sorted most recently watched first."""
    uid = str(
        validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    )
    parsed = _parse_list_filters(filters)
    items = list_user_movie_states(
        uid,
        media_type=parsed["media_type"],
        watched=True,
        sort_field="last_watched_at",
        limit=parsed["limit"],
        skip=parsed["skip"],
    )
    return {
        "items": items,
        "count": len(items),
        "limit": parsed["limit"],
        "skip": parsed["skip"],
    }


def get_profile_activity(
    target_user_id: Any,
    *,
    viewer_id: Any = None,
    category: str = "watched",
    media_type: str | None = None,
    search: str | None = None,
    page: int = 1,
    limit: int = 12,
) -> dict[str, Any]:
    """Return privacy-checked activity items and counts for a user's profile."""
    import math
    from bson import ObjectId
    from app.extensions import mongo
    from app.models.user_model import USER_COLLECTION
    from app.utils.errors import AuthorizationError, NotFoundError
    from app.utils.validators import validate_pagination_page

    uid = str(
        validate_object_id(
            str(target_user_id) if not isinstance(target_user_id, str) else target_user_id,
            "user_id",
        )
    )
    normalized_cat = (category or "watched").strip().lower()
    if normalized_cat not in {"watched", "watchlist", "rewatched", "ratings"}:
        raise ValidationError(
            message="Validation failed",
            errors={"category": "Must be 'watched', 'watchlist', 'rewatched', or 'ratings'."},
        )
    validated_media = validate_media_type(media_type, "media_type") if media_type else None
    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    db = mongo.get_db()
    target_user = db[USER_COLLECTION].find_one({"_id": ObjectId(uid)})
    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    is_owner = viewer_id is not None and str(viewer_id) == uid
    privacy = target_user.get("privacy_settings") or {}
    if not is_owner:
        visibility = privacy.get("profile_visibility", "public")
        if visibility == "private":
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if visibility == "followers":
            from app.models.follow_model import is_following_user

            if not viewer_id or not is_following_user(viewer_id, ObjectId(uid)):
                raise AuthorizationError(
                    message="This user's activity is visible to followers only.",
                    code="FORBIDDEN_FOLLOWERS_ONLY",
                )
        if normalized_cat == "watchlist" and not bool(privacy.get("show_watchlist", True)):
            raise AuthorizationError(
                message="This user's watchlist is private.",
                code="FORBIDDEN_PRIVATE_WATCHLIST",
            )

    all_states = list_user_movie_states(uid, limit=200, skip=0)
    watched_list = [s for s in all_states if s.get("watched")]
    watchlist_list = [s for s in all_states if s.get("in_watchlist")]
    rewatched_list = [s for s in all_states if int(s.get("watch_count", 0)) > 1]
    ratings_list = [
        s
        for s in all_states
        if isinstance(s.get("rating"), (int, float)) and not isinstance(s.get("rating"), bool)
    ]

    counts = {
        "watched": len(watched_list),
        "watchlist": len(watchlist_list),
        "rewatched": len(rewatched_list),
        "ratings": len(ratings_list),
    }

    bucket_map = {
        "watched": watched_list,
        "watchlist": watchlist_list,
        "rewatched": rewatched_list,
        "ratings": ratings_list,
    }
    selected = bucket_map[normalized_cat]

    if validated_media:
        selected = [s for s in selected if s.get("media_type") == validated_media]

    cleaned_search = (search or "").strip().lower()
    if cleaned_search:
        selected = [
            s
            for s in selected
            if cleaned_search in str((s.get("movie_snapshot") or {}).get("title") or "").lower()
        ]

    total = len(selected)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    page_items = selected[start : start + validated_limit]

    return {
        "user_id": uid,
        "category": normalized_cat,
        "items": page_items,
        "counts": counts,
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
    }


def get_watchlist(
    user_id: Any,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """List a user's watchlisted movies and TV shows sorted newest-added first."""
    uid = str(
        validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    )
    parsed = _parse_list_filters(filters)
    items = list_user_movie_states(
        uid,
        media_type=parsed["media_type"],
        in_watchlist=True,
        sort_field="watchlist_added_at",
        limit=parsed["limit"],
        skip=parsed["skip"],
    )
    return {
        "items": items,
        "count": len(items),
        "limit": parsed["limit"],
        "skip": parsed["skip"],
    }


def get_profile_activity(
    target_user_id: Any,
    *,
    viewer_id: Any = None,
    category: str = "watched",
    media_type: str | None = None,
    search: str | None = None,
    page: int = 1,
    limit: int = 12,
) -> dict[str, Any]:
    """Return privacy-checked activity items and counts for a user's profile."""
    import math
    from bson import ObjectId
    from app.extensions import mongo
    from app.models.user_model import USER_COLLECTION
    from app.utils.errors import AuthorizationError, NotFoundError
    from app.utils.validators import validate_pagination_page

    uid = str(
        validate_object_id(
            str(target_user_id) if not isinstance(target_user_id, str) else target_user_id,
            "user_id",
        )
    )
    normalized_cat = (category or "watched").strip().lower()
    if normalized_cat not in {"watched", "watchlist", "rewatched", "ratings"}:
        raise ValidationError(
            message="Validation failed",
            errors={"category": "Must be 'watched', 'watchlist', 'rewatched', or 'ratings'."},
        )
    validated_media = validate_media_type(media_type, "media_type") if media_type else None
    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    db = mongo.get_db()
    target_user = db[USER_COLLECTION].find_one({"_id": ObjectId(uid)})
    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    is_owner = viewer_id is not None and str(viewer_id) == uid
    privacy = target_user.get("privacy_settings") or {}
    if not is_owner:
        visibility = privacy.get("profile_visibility", "public")
        if visibility == "private":
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if visibility == "followers":
            from app.models.follow_model import is_following_user

            if not viewer_id or not is_following_user(viewer_id, ObjectId(uid)):
                raise AuthorizationError(
                    message="This user's activity is visible to followers only.",
                    code="FORBIDDEN_FOLLOWERS_ONLY",
                )
        if normalized_cat == "watchlist" and not bool(privacy.get("show_watchlist", True)):
            raise AuthorizationError(
                message="This user's watchlist is private.",
                code="FORBIDDEN_PRIVATE_WATCHLIST",
            )

    all_states = list_user_movie_states(uid, limit=200, skip=0)
    watched_list = [s for s in all_states if s.get("watched")]
    watchlist_list = [s for s in all_states if s.get("in_watchlist")]
    rewatched_list = [s for s in all_states if int(s.get("watch_count", 0)) > 1]
    ratings_list = [
        s
        for s in all_states
        if isinstance(s.get("rating"), (int, float)) and not isinstance(s.get("rating"), bool)
    ]

    counts = {
        "watched": len(watched_list),
        "watchlist": len(watchlist_list),
        "rewatched": len(rewatched_list),
        "ratings": len(ratings_list),
    }

    bucket_map = {
        "watched": watched_list,
        "watchlist": watchlist_list,
        "rewatched": rewatched_list,
        "ratings": ratings_list,
    }
    selected = bucket_map[normalized_cat]

    if validated_media:
        selected = [s for s in selected if s.get("media_type") == validated_media]

    cleaned_search = (search or "").strip().lower()
    if cleaned_search:
        selected = [
            s
            for s in selected
            if cleaned_search in str((s.get("movie_snapshot") or {}).get("title") or "").lower()
        ]

    total = len(selected)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    page_items = selected[start : start + validated_limit]

    return {
        "user_id": uid,
        "category": normalized_cat,
        "items": page_items,
        "counts": counts,
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
    }
