"""MongoDB verdicts collection model, indexes, and dynamic verdict catalog operations."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import DatabaseConnectionError, ValidationError

logger = logging.getLogger(__name__)

VERDICTS_COLLECTION = "verdicts"

_VERDICT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")

DEFAULT_VERDICTS: tuple[dict[str, Any], ...] = (
    {
        "verdict_id": "masterpiece",
        "name": "Masterpiece",
        "description": "An unforgettable, top-tier cinematic achievement.",
        "emoji": "\U0001F3C6",
        "badge_color": "#eab308",
        "is_active": True,
        "display_order": 1,
    },
    {
        "verdict_id": "worth_it",
        "name": "Worth Watching",
        "description": "A rewarding watch you'll be glad you experienced.",
        "emoji": "\U0001F37F",
        "badge_color": "#10b981",
        "is_active": True,
        "display_order": 2,
    },
    {
        "verdict_id": "one_time_watch",
        "name": "One-Time Watch",
        "description": "Enjoyable enough once, even with a few flaws.",
        "emoji": "\U0001F44D",
        "badge_color": "#3b82f6",
        "is_active": True,
        "display_order": 3,
    },
    {
        "verdict_id": "skip",
        "name": "Skip",
        "description": "Falls short and is probably worth passing on.",
        "emoji": "\u23ED\uFE0F",
        "badge_color": "#ef4444",
        "is_active": True,
        "display_order": 4,
    },
)


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def validate_verdict_id(verdict_id: Any, field_name: str = "verdict_id") -> str:
    """Validate stable verdict identifier format."""
    if not isinstance(verdict_id, str) or not verdict_id.strip():
        raise ValidationError(errors={field_name: f"{field_name} must be a non-empty string."})
    cleaned = verdict_id.strip().lower()
    if not _VERDICT_ID_RE.match(cleaned):
        raise ValidationError(
            errors={
                field_name: f"{field_name} must be 2-40 lowercase letters, numbers, '-' or '_'."
            }
        )
    return cleaned


def _serialize_verdict(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "verdict_id": doc["verdict_id"],
        "name": doc["name"],
        "description": doc.get("description", ""),
        "emoji": doc.get("emoji", ""),
        "badge_color": doc.get("badge_color", "#64748b"),
        "is_active": bool(doc.get("is_active", True)),
        "display_order": int(doc.get("display_order", 0)),
    }


def ensure_verdict_indexes(db: Database[Any] | None = None) -> None:
    """Create verdict indexes idempotently and seed default verdicts if empty."""
    target_db = _resolve_db(db)
    col = target_db[VERDICTS_COLLECTION]
    try:
        col.create_indexes(
            [
                IndexModel(
                    [("verdict_id", ASCENDING)],
                    unique=True,
                    name="uq_verdicts_verdict_id",
                ),
                IndexModel(
                    [("is_active", ASCENDING), ("display_order", ASCENDING)],
                    name="idx_verdicts_active_order",
                ),
            ]
        )
        if col.count_documents({}, limit=1) == 0:
            now = utc_now()
            docs = [
                {
                    **item,
                    "created_at": now,
                    "updated_at": now,
                }
                for item in DEFAULT_VERDICTS
            ]
            col.insert_many(docs)
    except PyMongoError as exc:
        logger.error(
            "Failed to initialize verdicts collection",
            extra={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize verdicts.",
            details={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def list_verdicts(
    *,
    include_inactive: bool = False,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """List verdicts sorted by display_order."""
    target_db = _resolve_db(db)
    ensure_verdict_indexes(target_db)
    query: dict[str, Any] = {} if include_inactive else {"is_active": True}
    try:
        cursor = target_db[VERDICTS_COLLECTION].find(query).sort("display_order", ASCENDING)
        return [_serialize_verdict(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list verdicts",
            extra={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to load verdicts.",
            details={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_verdict_by_id(
    verdict_id: Any,
    *,
    active_only: bool = False,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch a single verdict by verdict_id."""
    cleaned_id = validate_verdict_id(verdict_id, "verdict_id")
    target_db = _resolve_db(db)
    ensure_verdict_indexes(target_db)
    query: dict[str, Any] = {"verdict_id": cleaned_id}
    if active_only:
        query["is_active"] = True
    try:
        doc = target_db[VERDICTS_COLLECTION].find_one(query)
        return _serialize_verdict(doc) if doc else None
    except PyMongoError as exc:
        logger.error(
            "Failed to fetch verdict",
            extra={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to load verdict.",
            details={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_verdicts_by_ids(
    verdict_ids: list[str],
    *,
    include_inactive: bool = True,
    db: Database[Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Batch-fetch verdict metadata for a list of verdict IDs."""
    cleaned_ids = list({vid.strip().lower() for vid in verdict_ids if isinstance(vid, str) and vid.strip()})
    if not cleaned_ids:
        return {}
    target_db = _resolve_db(db)
    ensure_verdict_indexes(target_db)
    query: dict[str, Any] = {"verdict_id": {"$in": cleaned_ids}}
    if not include_inactive:
        query["is_active"] = True
    try:
        cursor = target_db[VERDICTS_COLLECTION].find(query)
        return {doc["verdict_id"]: _serialize_verdict(doc) for doc in cursor}
    except PyMongoError as exc:
        logger.error(
            "Failed to batch-load verdicts",
            extra={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to load verdicts.",
            details={"collection": VERDICTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
