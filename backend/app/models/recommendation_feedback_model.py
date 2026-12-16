"""MongoDB recommendation_feedback collection model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import (
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

RECOMMENDATION_FEEDBACK_COLLECTION = "recommendation_feedback"
FEEDBACK_TYPES: tuple[str, ...] = (
    "liked",
    "disliked",
    "not_interested",
    "already_watched",
)
_FEEDBACK_TYPE_SET: frozenset[str] = frozenset(FEEDBACK_TYPES)


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def validate_feedback_type(value: Any, field_name: str = "feedback_type") -> str:
    """Validate supported recommendation feedback types."""
    if not isinstance(value, str):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"Must be one of: {', '.join(FEEDBACK_TYPES)}."},
        )
    normalized = value.strip().lower()
    if normalized not in _FEEDBACK_TYPE_SET:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"Must be one of: {', '.join(FEEDBACK_TYPES)}."},
        )
    return normalized


def _serialize_feedback(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "media_type": doc["media_type"],
        "feedback_type": doc["feedback_type"],
        "reason": doc.get("reason") or "",
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_recommendation_feedback_indexes(db: Database[Any] | None = None) -> None:
    """Create unique (user_id, media_type, tmdb_id) and query indexes idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[RECOMMENDATION_FEEDBACK_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING), ("media_type", ASCENDING), ("tmdb_id", ASCENDING)],
                    unique=True,
                    name="uq_rec_feedback_user_media_tmdb",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("feedback_type", ASCENDING), ("updated_at", DESCENDING)],
                    name="idx_rec_feedback_user_type_updated",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure recommendation_feedback indexes",
            extra={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize recommendation feedback indexes.",
            details={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def upsert_recommendation_feedback(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any,
    feedback_type: Any,
    *,
    reason: str = "",
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create or update user feedback for a recommended title atomically."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    ftype = validate_feedback_type(feedback_type, "feedback_type")

    target_db = _resolve_db(db)
    ensure_recommendation_feedback_indexes(target_db)
    now = utc_now()

    try:
        doc = target_db[RECOMMENDATION_FEEDBACK_COLLECTION].find_one_and_update(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid},
            {
                "$set": {
                    "feedback_type": ftype,
                    "reason": reason,
                    "updated_at": now,
                },
                "$setOnInsert": {
                    "user_id": uid,
                    "media_type": mtype,
                    "tmdb_id": tid,
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return _serialize_feedback(doc)
    except PyMongoError as exc:
        logger.error(
            "Failed to upsert recommendation feedback",
            extra={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save recommendation feedback.",
            details={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def delete_recommendation_feedback(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Remove user feedback for a specific recommended title."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")

    target_db = _resolve_db(db)
    try:
        res = target_db[RECOMMENDATION_FEEDBACK_COLLECTION].delete_one(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid}
        )
        return res.deleted_count > 0
    except PyMongoError as exc:
        logger.error(
            "Failed to delete recommendation feedback",
            extra={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to remove recommendation feedback.",
            details={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def list_recommendation_feedback(
    user_id: Any,
    *,
    feedback_type: Any = None,
    media_type: Any = None,
    limit: int = 200,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """List recommendation feedback records for a user."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=200, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )

    query: dict[str, Any] = {"user_id": uid}
    if feedback_type is not None:
        query["feedback_type"] = validate_feedback_type(feedback_type, "feedback_type")
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")

    target_db = _resolve_db(db)
    try:
        cursor = (
            target_db[RECOMMENDATION_FEEDBACK_COLLECTION]
            .find(query)
            .sort("updated_at", DESCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_feedback(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list recommendation feedback",
            extra={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to list recommendation feedback.",
            details={"collection": RECOMMENDATION_FEEDBACK_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
