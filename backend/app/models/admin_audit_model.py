"""MongoDB admin_audit_logs collection model and indexes (Phase 5.4)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now

logger = logging.getLogger(__name__)

ADMIN_AUDIT_COLLECTION = "admin_audit_logs"


def ensure_admin_audit_indexes(db: Database[Any]) -> None:
    """Create indexes on admin_audit_logs idempotently."""
    db[ADMIN_AUDIT_COLLECTION].create_indexes(
        [
            IndexModel([("created_at", DESCENDING)], name="idx_admin_audit_created"),
            IndexModel([("admin_id", ASCENDING), ("created_at", DESCENDING)], name="idx_admin_audit_admin_created"),
            IndexModel([("action", ASCENDING), ("created_at", DESCENDING)], name="idx_admin_audit_action_created"),
            IndexModel([("target_type", ASCENDING), ("target_id", ASCENDING)], name="idx_admin_audit_target"),
        ]
    )


def _as_utc_iso(dt: Any) -> str | None:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(dt) if dt is not None else None


def serialize_audit_log(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "admin_id": str(doc.get("admin_id") or ""),
        "admin_username": doc.get("admin_username"),
        "action": doc.get("action", ""),
        "target_type": doc.get("target_type", ""),
        "target_id": str(doc.get("target_id") or ""),
        "reason": doc.get("reason", ""),
        "details": dict(doc.get("details") or {}),
        "created_at": _as_utc_iso(doc.get("created_at")),
    }


def record_admin_audit(
    *,
    admin_id: Any,
    admin_username: str | None = None,
    action: str,
    target_type: str,
    target_id: Any,
    reason: str = "",
    details: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Persist an auditable administrative action without storing secrets."""
    now = utc_now()
    safe_details = {
        k: v
        for k, v in (details or {}).items()
        if not any(secret_kw in k.lower() for secret_kw in ("key", "token", "secret", "password"))
    }
    doc = {
        "admin_id": str(admin_id),
        "admin_username": admin_username,
        "action": str(action).strip(),
        "target_type": str(target_type).strip(),
        "target_id": str(target_id),
        "reason": str(reason or "").strip()[:300],
        "details": safe_details,
        "created_at": now,
    }
    try:
        db = mongo.get_db()
        ensure_admin_audit_indexes(db)
        res = db[ADMIN_AUDIT_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return serialize_audit_log(doc)
    except PyMongoError as exc:
        logger.warning("Failed to persist admin audit log", extra={"error_type": type(exc).__name__})
        return None


def list_admin_audit_logs(
    *,
    action: str | None = None,
    target_id: str | None = None,
    page: int = 1,
    limit: int = 25,
) -> dict[str, Any]:
    """Query paginated admin audit logs."""
    db = mongo.get_db()
    ensure_admin_audit_indexes(db)
    query: dict[str, Any] = {}
    if action:
        query["action"] = str(action).strip()
    if target_id:
        query["target_id"] = str(target_id).strip()

    total = db[ADMIN_AUDIT_COLLECTION].count_documents(query)
    skip = (max(1, page) - 1) * limit
    docs = list(
        db[ADMIN_AUDIT_COLLECTION]
        .find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return {
        "items": [serialize_audit_log(d) for d in docs],
        "page": page,
        "limit": limit,
        "total": total,
        "has_next": page * limit < total,
    }
