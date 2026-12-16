"""MongoDB content_reports collection model and indexes (Phase 5.4)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

CONTENT_REPORTS_COLLECTION = "content_reports"
VALID_REPORT_TARGETS: frozenset[str] = frozenset({"review", "comment", "profile"})
VALID_REPORT_STATUSES: frozenset[str] = frozenset({"open", "resolved", "dismissed"})


def ensure_content_report_indexes(db: Database[Any]) -> None:
    """Create indexes on content_reports idempotently."""
    db[CONTENT_REPORTS_COLLECTION].create_indexes(
        [
            IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="idx_content_reports_status_created"),
            IndexModel([("target_type", ASCENDING), ("target_id", ASCENDING)], name="idx_content_reports_target"),
            IndexModel([("reporter_id", ASCENDING), ("created_at", DESCENDING)], name="idx_content_reports_reporter"),
        ]
    )


def _as_utc_iso(dt: Any) -> str | None:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(dt) if dt is not None else None


def serialize_content_report(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "reporter_id": str(doc.get("reporter_id") or ""),
        "target_type": doc.get("target_type", ""),
        "target_id": str(doc.get("target_id") or ""),
        "reason": doc.get("reason", ""),
        "details": doc.get("details", ""),
        "status": doc.get("status", "open"),
        "reviewed_by": str(doc["reviewed_by"]) if doc.get("reviewed_by") else None,
        "reviewed_at": _as_utc_iso(doc.get("reviewed_at")),
        "resolution_note": doc.get("resolution_note", ""),
        "created_at": _as_utc_iso(doc.get("created_at")),
    }


def create_content_report(
    *,
    reporter_id: Any,
    target_type: str,
    target_id: str,
    reason: str,
    details: str = "",
) -> dict[str, Any]:
    """Create a user-submitted content report for admin moderation review."""
    ttype = str(target_type or "").strip().lower()
    if ttype not in VALID_REPORT_TARGETS:
        raise ValidationError(
            message="Validation failed",
            errors={"target_type": "target_type must be 'review', 'comment', or 'profile'."},
        )
    tid_oid = validate_object_id(target_id, "target_id")
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3 or len(clean_reason) > 200:
        raise ValidationError(
            message="Validation failed",
            errors={"reason": "reason must be between 3 and 200 characters."},
        )

    now = utc_now()
    db = mongo.get_db()
    ensure_content_report_indexes(db)
    existing_open = db[CONTENT_REPORTS_COLLECTION].find_one(
        {
            "reporter_id": str(reporter_id),
            "target_type": ttype,
            "target_id": str(tid_oid),
            "status": "open",
        }
    )
    if existing_open:
        raise ConflictError(
            message="You already have an open report for this content.",
            code="DUPLICATE_REPORT",
        )
    doc = {
        "reporter_id": str(reporter_id),
        "target_type": ttype,
        "target_id": str(tid_oid),
        "reason": clean_reason,
        "details": str(details or "").strip()[:500],
        "status": "open",
        "reviewed_by": None,
        "reviewed_at": None,
        "resolution_note": "",
        "created_at": now,
    }
    res = db[CONTENT_REPORTS_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    return serialize_content_report(doc)


def list_content_reports(
    *,
    status: str | None = None,
    target_type: str | None = None,
    page: int = 1,
    limit: int = 25,
) -> dict[str, Any]:
    """List content reports for admin moderation."""
    db = mongo.get_db()
    ensure_content_report_indexes(db)
    query: dict[str, Any] = {}
    if status and status in VALID_REPORT_STATUSES:
        query["status"] = status
    if target_type and target_type in VALID_REPORT_TARGETS:
        query["target_type"] = target_type

    total = db[CONTENT_REPORTS_COLLECTION].count_documents(query)
    skip = (max(1, page) - 1) * limit
    docs = list(
        db[CONTENT_REPORTS_COLLECTION]
        .find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return {
        "items": [serialize_content_report(d) for d in docs],
        "page": page,
        "limit": limit,
        "total": total,
        "has_next": page * limit < total,
    }


def resolve_content_report(
    report_id: Any,
    *,
    admin_id: Any,
    new_status: str,
    resolution_note: str = "",
) -> dict[str, Any]:
    """Mark a content report as resolved or dismissed."""
    rid = validate_object_id(report_id, "report_id")
    if new_status not in {"resolved", "dismissed"}:
        raise ValidationError(message="Validation failed", errors={"status": "Invalid report resolution status."})

    db = mongo.get_db()
    ensure_content_report_indexes(db)
    updated = db[CONTENT_REPORTS_COLLECTION].find_one_and_update(
        {"_id": ObjectId(rid)},
        {
            "$set": {
                "status": new_status,
                "reviewed_by": str(admin_id),
                "reviewed_at": utc_now(),
                "resolution_note": str(resolution_note or "").strip()[:300],
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Content report not found.", code="REPORT_NOT_FOUND")
    return serialize_content_report(updated)
