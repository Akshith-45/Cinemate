"""MongoDB activity_events collection model, indexes, and append-only event operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import (
    check_no_nosql_operators,
    validate_activity_event_type,
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

ACTIVITY_EVENTS_COLLECTION = "activity_events"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _validate_event_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (dict, list)):
        check_no_nosql_operators(value, path="value")
        return value
    raise ValidationError(errors={"value": "Event value must be a JSON-compatible primitive, object, or list."})


def _serialize_activity_event(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "media_type": doc["media_type"],
        "event_type": doc["event_type"],
        "value": doc.get("value"),
        "occurred_at": _as_utc(doc["occurred_at"]),
    }


def ensure_activity_event_indexes(db: Database[Any] | None = None) -> None:
    """Create query indexes on activity_events idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "activity_events", _create_activity_event_indexes)


def _create_activity_event_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[ACTIVITY_EVENTS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING), ("occurred_at", DESCENDING)],
                    name="idx_activity_events_user_occurred",
                ),
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("event_type", ASCENDING),
                        ("occurred_at", DESCENDING),
                    ],
                    name="idx_activity_events_user_type_occurred",
                ),
                IndexModel(
                    [
                        ("tmdb_id", ASCENDING),
                        ("media_type", ASCENDING),
                        ("occurred_at", DESCENDING),
                    ],
                    name="idx_activity_events_media_occurred",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure activity_events indexes",
            extra={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to initialize activity event indexes.",
            details={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc


def record_activity_event(
    *,
    user_id: Any,
    tmdb_id: Any,
    event_type: Any,
    media_type: Any = "movie",
    value: Any = None,
    occurred_at: datetime | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Append a validated, timestamped user interaction event."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    etype = validate_activity_event_type(event_type, "event_type")
    cleaned_value = _validate_event_value(value)

    if occurred_at is not None:
        if not isinstance(occurred_at, datetime):
            raise ValidationError(errors={"occurred_at": "occurred_at must be a datetime."})
        resolved_occurred_at = _as_utc(occurred_at)
    else:
        resolved_occurred_at = utc_now()

    target_db = _resolve_db(db)
    ensure_activity_event_indexes(target_db)

    doc: dict[str, Any] = {
        "user_id": uid,
        "tmdb_id": tid,
        "media_type": mtype,
        "event_type": etype,
        "value": cleaned_value,
        "occurred_at": resolved_occurred_at,
    }

    try:
        res = target_db[ACTIVITY_EVENTS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
    except PyMongoError as exc:
        logger.error(
            "Failed to record activity event",
            extra={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to record activity event.",
            details={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    return _serialize_activity_event(doc)


def list_activity_events(
    user_id: Any,
    *,
    event_type: Any = None,
    media_type: Any = None,
    limit: int = 50,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """Query a user's activity events ordered most-recent first."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=200, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )

    query: dict[str, Any] = {"user_id": uid}
    if event_type is not None:
        query["event_type"] = validate_activity_event_type(event_type, "event_type")
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")

    target_db = _resolve_db(db)
    try:
        cursor = (
            target_db[ACTIVITY_EVENTS_COLLECTION]
            .find(query)
            .sort("occurred_at", DESCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_activity_event(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list activity events",
            extra={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to query activity events.",
            details={
                "collection": ACTIVITY_EVENTS_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc
