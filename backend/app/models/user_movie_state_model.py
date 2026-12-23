"""MongoDB user_movie_states collection model, indexes, and state operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.models.verdict_model import validate_verdict_id
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import (
    validate_media_type,
    validate_movie_snapshot,
    validate_number_range,
    validate_object_id,
    validate_rating,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

USER_MOVIE_STATES_COLLECTION = "user_movie_states"

_DEFAULT_STATE_FIELDS: dict[str, Any] = {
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
    "verdict_id": None,
    "movie_snapshot": {},
}

_MUTABLE_STATE_FIELDS: frozenset[str] = frozenset(_DEFAULT_STATE_FIELDS.keys())
_ALLOWED_STATE_SORT_FIELDS: frozenset[str] = frozenset(
    {
        "updated_at",
        "created_at",
        "last_watched_at",
        "first_watched_at",
        "watchlist_added_at",
        "liked_at",
        "rated_at",
    }
)


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _validate_optional_utc_dt(value: Any, field_name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise ValidationError(errors={field_name: f"{field_name} must be a datetime."})
    return _as_utc(value)


def _serialize_user_movie_state(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "media_type": doc["media_type"],
        "watched": bool(doc.get("watched", False)),
        "watch_count": int(doc.get("watch_count", 0)),
        "first_watched_at": _as_utc(doc.get("first_watched_at")),
        "last_watched_at": _as_utc(doc.get("last_watched_at")),
        "in_watchlist": bool(doc.get("in_watchlist", False)),
        "watchlist_added_at": _as_utc(doc.get("watchlist_added_at")),
        "liked": bool(doc.get("liked", False)),
        "liked_at": _as_utc(doc.get("liked_at")),
        "rating": doc.get("rating"),
        "rated_at": _as_utc(doc.get("rated_at")),
        "verdict_id": doc.get("verdict_id"),
        "movie_snapshot": doc.get("movie_snapshot") or {},
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_user_movie_state_indexes(db: Database[Any] | None = None) -> None:
    """Create unique and query indexes on user_movie_states idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "user_movie_states", _create_user_movie_state_indexes)


def _create_user_movie_state_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[USER_MOVIE_STATES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("media_type", ASCENDING),
                        ("tmdb_id", ASCENDING),
                    ],
                    unique=True,
                    name="uq_user_movie_state_item",
                ),
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("watched", ASCENDING),
                        ("last_watched_at", DESCENDING),
                    ],
                    name="idx_user_movie_state_watched",
                ),
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("in_watchlist", ASCENDING),
                        ("watchlist_added_at", DESCENDING),
                    ],
                    name="idx_user_movie_state_watchlist",
                ),
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("liked", ASCENDING),
                        ("liked_at", DESCENDING),
                    ],
                    name="idx_user_movie_state_liked",
                ),
                IndexModel(
                    [
                        ("tmdb_id", ASCENDING),
                        ("media_type", ASCENDING),
                        ("rating", ASCENDING),
                    ],
                    name="idx_user_movie_state_media_rating",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure user_movie_states indexes",
            extra={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to initialize user movie state indexes.",
            details={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc


def _validate_state_updates(updates: dict[str, Any] | None) -> dict[str, Any]:
    if not updates:
        return {}
    if not isinstance(updates, dict):
        raise ValidationError(errors={"updates": "updates must be a dictionary."})

    unexpected = sorted(set(updates.keys()) - _MUTABLE_STATE_FIELDS)
    if unexpected:
        raise ValidationError(
            errors={key: "Unsupported user movie state field." for key in unexpected}
        )

    cleaned: dict[str, Any] = {}
    for bool_field in ("watched", "in_watchlist", "liked"):
        if bool_field in updates:
            val = updates[bool_field]
            if not isinstance(val, bool):
                raise ValidationError(errors={bool_field: f"{bool_field} must be a boolean."})
            cleaned[bool_field] = val

    if "watch_count" in updates:
        cleaned["watch_count"] = int(
            validate_number_range(
                updates["watch_count"],
                "watch_count",
                min_val=0,
                max_val=100_000,
                integer_only=True,
            )
        )

    for dt_field in ("first_watched_at", "last_watched_at", "watchlist_added_at", "liked_at", "rated_at"):
        if dt_field in updates:
            cleaned[dt_field] = _validate_optional_utc_dt(updates[dt_field], dt_field)

    if "rating" in updates:
        cleaned["rating"] = validate_rating(updates["rating"], allow_none=True)

    if "verdict_id" in updates:
        raw_vid = updates["verdict_id"]
        cleaned["verdict_id"] = validate_verdict_id(raw_vid, "verdict_id") if raw_vid is not None else None

    if "movie_snapshot" in updates:
        cleaned["movie_snapshot"] = validate_movie_snapshot(updates["movie_snapshot"])

    return cleaned


def get_user_movie_state(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch a single user-media interaction state document."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    target_db = _resolve_db(db)

    try:
        doc = target_db[USER_MOVIE_STATES_COLLECTION].find_one(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid}
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to read user movie state",
            extra={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to read user movie state.",
            details={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    return _serialize_user_movie_state(doc) if doc else None


def upsert_user_movie_state(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    updates: dict[str, Any] | None = None,
    movie_snapshot: dict[str, Any] | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create or update a user's movie/TV interaction state safely."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")

    cleaned_updates = _validate_state_updates(updates)
    if movie_snapshot is not None:
        cleaned_updates["movie_snapshot"] = validate_movie_snapshot(movie_snapshot)

    now = utc_now()
    set_fields: dict[str, Any] = {
        **cleaned_updates,
        "updated_at": now,
    }
    set_on_insert: dict[str, Any] = {
        "user_id": uid,
        "tmdb_id": tid,
        "media_type": mtype,
        "created_at": now,
    }
    for field_name, default_val in _DEFAULT_STATE_FIELDS.items():
        if field_name not in set_fields:
            set_on_insert[field_name] = dict(default_val) if isinstance(default_val, dict) else default_val

    target_db = _resolve_db(db)
    ensure_user_movie_state_indexes(target_db)

    try:
        doc = target_db[USER_MOVIE_STATES_COLLECTION].find_one_and_update(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid},
            {
                "$set": set_fields,
                "$setOnInsert": set_on_insert,
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to upsert user movie state",
            extra={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to persist user movie state.",
            details={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    return _serialize_user_movie_state(doc)


def list_user_movie_states(
    user_id: Any,
    *,
    media_type: Any = None,
    watched: bool | None = None,
    in_watchlist: bool | None = None,
    liked: bool | None = None,
    sort_field: str = "updated_at",
    limit: int = 50,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """Query user movie/TV states with optional filters and pagination."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    if sort_field not in _ALLOWED_STATE_SORT_FIELDS:
        raise ValidationError(
            errors={
                "sort_by": f"Unsupported sort field '{sort_field}'."
            }
        )
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=200, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )

    query: dict[str, Any] = {"user_id": uid}
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")
    if watched is not None:
        if not isinstance(watched, bool):
            raise ValidationError(errors={"watched": "watched must be a boolean."})
        query["watched"] = watched
    if in_watchlist is not None:
        if not isinstance(in_watchlist, bool):
            raise ValidationError(errors={"in_watchlist": "in_watchlist must be a boolean."})
        query["in_watchlist"] = in_watchlist
    if liked is not None:
        if not isinstance(liked, bool):
            raise ValidationError(errors={"liked": "liked must be a boolean."})
        query["liked"] = liked

    target_db = _resolve_db(db)
    try:
        cursor = (
            target_db[USER_MOVIE_STATES_COLLECTION]
            .find(query)
            .sort(sort_field, DESCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_user_movie_state(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list user movie states",
            extra={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to query user movie states.",
            details={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc


def delete_user_movie_state(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Delete a user movie/TV state document."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    target_db = _resolve_db(db)

    try:
        result = target_db[USER_MOVIE_STATES_COLLECTION].delete_one(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid}
        )
        return result.deleted_count > 0
    except PyMongoError as exc:
        logger.error(
            "Failed to delete user movie state",
            extra={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to delete user movie state.",
            details={
                "collection": USER_MOVIE_STATES_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc
