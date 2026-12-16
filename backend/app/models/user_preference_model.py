"""MongoDB user_preferences collection model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

USER_PREFERENCES_COLLECTION = "user_preferences"

PREFERENCE_DIMENSIONS: tuple[str, ...] = (
    "genres",
    "themes",
    "keywords",
    "storytelling_patterns",
    "tones",
    "directors",
    "actors",
    "languages",
    "decades",
)


def empty_preference_dimensions() -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Return a clean empty preference structure across all supported dimensions."""
    return {
        dim: {"positive": [], "negative": []}
        for dim in PREFERENCE_DIMENSIONS
    }


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_user_preferences(doc: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "has_explicit_preferences": bool(doc.get("has_explicit_preferences", False)),
        "normalized_tag_weights": dict(doc.get("normalized_tag_weights") or {}),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }
    for dim in PREFERENCE_DIMENSIONS:
        raw_dim = doc.get(dim) or {}
        payload[dim] = {
            "positive": list(raw_dim.get("positive") or []),
            "negative": list(raw_dim.get("negative") or []),
        }
    return payload


def ensure_user_preference_indexes(db: Database[Any] | None = None) -> None:
    """Create unique user_id and updated_at indexes on user_preferences idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[USER_PREFERENCES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING)],
                    unique=True,
                    name="uq_user_preferences_user_id",
                ),
                IndexModel(
                    [("updated_at", DESCENDING)],
                    name="idx_user_preferences_updated_at",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure user_preferences indexes",
            extra={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize user preference indexes.",
            details={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_user_preferences(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve a user's explicit preferences document by user_id."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        doc = target_db[USER_PREFERENCES_COLLECTION].find_one({"user_id": uid})
        return _serialize_user_preferences(doc) if doc else None
    except PyMongoError as exc:
        logger.error(
            "Failed to read user preferences",
            extra={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read user preferences.",
            details={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def upsert_user_preferences(
    user_id: Any,
    *,
    preference_data: dict[str, Any],
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create or update a user's explicit preferences atomically."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    if not isinstance(preference_data, dict):
        raise ValidationError(errors={"preference_data": "preference_data must be a dictionary."})

    target_db = _resolve_db(db)
    ensure_user_preference_indexes(target_db)

    now = utc_now()
    set_fields: dict[str, Any] = {
        "has_explicit_preferences": bool(preference_data.get("has_explicit_preferences", False)),
        "normalized_tag_weights": dict(preference_data.get("normalized_tag_weights") or {}),
        "updated_at": now,
    }
    for dim in PREFERENCE_DIMENSIONS:
        raw_dim = preference_data.get(dim) or {}
        set_fields[dim] = {
            "positive": list(raw_dim.get("positive") or []),
            "negative": list(raw_dim.get("negative") or []),
        }

    try:
        doc = target_db[USER_PREFERENCES_COLLECTION].find_one_and_update(
            {"user_id": uid},
            {
                "$set": set_fields,
                "$setOnInsert": {
                    "user_id": uid,
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return _serialize_user_preferences(doc)
    except DuplicateKeyError:
        doc = target_db[USER_PREFERENCES_COLLECTION].find_one({"user_id": uid})
        if doc:
            return _serialize_user_preferences(doc)
        raise DatabaseConnectionError(
            message="Duplicate user preferences conflict.",
            details={"collection": USER_PREFERENCES_COLLECTION},
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to save user preferences",
            extra={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save user preferences.",
            details={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def reset_user_preferences_record(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Reset all explicit preference dimensions to empty while keeping the record."""
    empty = empty_preference_dimensions()
    return upsert_user_preferences(
        user_id,
        preference_data={
            **empty,
            "has_explicit_preferences": False,
            "normalized_tag_weights": {},
        },
        db=db,
    )


def delete_user_preferences(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Delete a user's explicit preferences document."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        result = target_db[USER_PREFERENCES_COLLECTION].delete_one({"user_id": uid})
        return result.deleted_count > 0
    except PyMongoError as exc:
        logger.error(
            "Failed to delete user preferences",
            extra={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to delete user preferences.",
            details={"collection": USER_PREFERENCES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
