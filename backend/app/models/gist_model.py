"""MongoDB user_gists collection model, indexes, and persistence operations."""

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
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

USER_GISTS_COLLECTION = "user_gists"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_gist(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "version": int(doc.get("version", 1)),
        "evidence_hash": doc.get("evidence_hash", ""),
        "evidence_snapshot": dict(doc.get("evidence_snapshot") or {}),
        "gist": dict(doc.get("gist") or {}),
        "confidence": float(doc.get("confidence", 0.0)),
        "insufficient_activity": bool(doc.get("insufficient_activity", True)),
        "generated_at": _as_utc(doc.get("generated_at")),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_user_gist_indexes(db: Database[Any] | None = None) -> None:
    """Create unique user_id and updated_at indexes on user_gists idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[USER_GISTS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING)],
                    unique=True,
                    name="uq_user_gists_user_id",
                ),
                IndexModel(
                    [("updated_at", DESCENDING)],
                    name="idx_user_gists_updated_at",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure user_gists indexes",
            extra={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize user gist indexes.",
            details={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_user_gist(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve a user's stored cinematic Gist by user_id."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        doc = target_db[USER_GISTS_COLLECTION].find_one({"user_id": uid})
        return _serialize_gist(doc) if doc else None
    except PyMongoError as exc:
        logger.error(
            "Failed to read user gist",
            extra={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read user gist.",
            details={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def upsert_user_gist(
    user_id: Any,
    *,
    evidence_hash: str,
    evidence_snapshot: dict[str, Any],
    gist_payload: dict[str, Any],
    confidence: float,
    insufficient_activity: bool,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create or update a user's stored Gist, incrementing version atomically."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    if not isinstance(gist_payload, dict) or not isinstance(evidence_snapshot, dict):
        raise ValidationError(errors={"gist": "Gist and evidence payloads must be dictionaries."})

    target_db = _resolve_db(db)
    ensure_user_gist_indexes(target_db)
    now = utc_now()

    try:
        doc = target_db[USER_GISTS_COLLECTION].find_one_and_update(
            {"user_id": uid},
            {
                "$set": {
                    "evidence_hash": str(evidence_hash),
                    "evidence_snapshot": dict(evidence_snapshot),
                    "gist": dict(gist_payload),
                    "confidence": round(float(confidence), 4),
                    "insufficient_activity": bool(insufficient_activity),
                    "generated_at": now,
                    "updated_at": now,
                },
                "$inc": {"version": 1},
                "$setOnInsert": {
                    "user_id": uid,
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return _serialize_gist(doc)
    except PyMongoError as exc:
        logger.error(
            "Failed to persist user gist",
            extra={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save user gist.",
            details={"collection": USER_GISTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
