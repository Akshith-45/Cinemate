"""MongoDB-backed idempotent background job queue model and indexes (Phase 6.1)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.extensions import mongo
from app.models.user_model import utc_now

logger = logging.getLogger(__name__)

BACKGROUND_JOBS_COLLECTION = "background_jobs"
VALID_JOB_STATUSES: frozenset[str] = frozenset({"pending", "running", "completed", "failed"})


def ensure_background_job_indexes(db: Database[Any]) -> None:
    """Create indexes on background_jobs idempotently."""
    db[BACKGROUND_JOBS_COLLECTION].create_indexes(
        [
            IndexModel([("status", ASCENDING), ("created_at", ASCENDING)], name="idx_bg_jobs_status_created"),
            IndexModel(
                [("idempotency_key", ASCENDING)],
                unique=True,
                partialFilterExpression={"status": {"$in": ["pending", "running"]}},
                name="uq_bg_jobs_active_idempotency",
            ),
            IndexModel([("created_at", DESCENDING)], name="idx_bg_jobs_created_desc"),
        ]
    )


def _as_iso(dt: Any) -> str | None:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(dt) if dt is not None else None


def serialize_job(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "job_type": doc.get("job_type", ""),
        "idempotency_key": doc.get("idempotency_key", ""),
        "status": doc.get("status", "pending"),
        "attempts": int(doc.get("attempts", 0)),
        "max_attempts": int(doc.get("max_attempts", 3)),
        "last_error": doc.get("last_error"),
        "result": doc.get("result"),
        "created_at": _as_iso(doc.get("created_at")),
        "updated_at": _as_iso(doc.get("updated_at")),
        "completed_at": _as_iso(doc.get("completed_at")),
    }


def enqueue_job(
    *,
    job_type: str,
    payload: dict[str, Any] | None = None,
    idempotency_key: str,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Enqueue an idempotent background job; returns existing active job on duplicate."""
    db = mongo.get_db()
    ensure_background_job_indexes(db)
    now = utc_now()
    doc = {
        "job_type": str(job_type).strip(),
        "payload": dict(payload or {}),
        "idempotency_key": str(idempotency_key).strip(),
        "status": "pending",
        "attempts": 0,
        "max_attempts": max(1, min(int(max_attempts), 5)),
        "last_error": None,
        "result": None,
        "locked_until": None,
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    try:
        res = db[BACKGROUND_JOBS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return serialize_job(doc)
    except DuplicateKeyError:
        existing = db[BACKGROUND_JOBS_COLLECTION].find_one(
            {"idempotency_key": doc["idempotency_key"], "status": {"$in": ["pending", "running"]}}
        )
        return serialize_job(existing) if existing else serialize_job(doc)


def claim_next_job(*, lock_seconds: int = 120) -> dict[str, Any] | None:
    """Atomically claim the oldest pending job for execution."""
    db = mongo.get_db()
    ensure_background_job_indexes(db)
    now = utc_now()
    return db[BACKGROUND_JOBS_COLLECTION].find_one_and_update(
        {"status": "pending"},
        {
            "$set": {
                "status": "running",
                "locked_until": now + timedelta(seconds=lock_seconds),
                "updated_at": now,
            },
            "$inc": {"attempts": 1},
        },
        sort=[("created_at", ASCENDING)],
        return_document=ReturnDocument.AFTER,
    )


def complete_job(job_id: Any, *, result: dict[str, Any] | None = None) -> dict[str, Any] | None:
    db = mongo.get_db()
    now = utc_now()
    oid = job_id if isinstance(job_id, ObjectId) else ObjectId(str(job_id))
    updated = db[BACKGROUND_JOBS_COLLECTION].find_one_and_update(
        {"_id": oid},
        {
            "$set": {
                "status": "completed",
                "result": dict(result or {}),
                "locked_until": None,
                "completed_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return serialize_job(updated) if updated else None


def fail_job(job_id: Any, *, error_message: str) -> dict[str, Any] | None:
    """Re-queue job if attempts < max_attempts, otherwise mark failed."""
    db = mongo.get_db()
    now = utc_now()
    oid = job_id if isinstance(job_id, ObjectId) else ObjectId(str(job_id))
    doc = db[BACKGROUND_JOBS_COLLECTION].find_one({"_id": oid})
    if not doc:
        return None
    attempts = int(doc.get("attempts", 1))
    max_attempts = int(doc.get("max_attempts", 3))
    new_status = "pending" if attempts < max_attempts else "failed"
    updated = db[BACKGROUND_JOBS_COLLECTION].find_one_and_update(
        {"_id": oid},
        {
            "$set": {
                "status": new_status,
                "last_error": str(error_message or "")[:300],
                "locked_until": None,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return serialize_job(updated) if updated else None


def recover_stale_running_jobs() -> int:
    """Reset jobs stuck in 'running' past locked_until back to 'pending' on restart."""
    db = mongo.get_db()
    ensure_background_job_indexes(db)
    now = utc_now()
    res = db[BACKGROUND_JOBS_COLLECTION].update_many(
        {"status": "running", "locked_until": {"$lt": now}},
        {"$set": {"status": "pending", "locked_until": None, "updated_at": now}},
    )
    return int(res.modified_count)


def list_jobs(*, limit: int = 25) -> list[dict[str, Any]]:
    db = mongo.get_db()
    ensure_background_job_indexes(db)
    docs = list(
        db[BACKGROUND_JOBS_COLLECTION]
        .find({})
        .sort([("created_at", DESCENDING)])
        .limit(max(1, min(int(limit), 100)))
    )
    return [serialize_job(d) for d in docs]
