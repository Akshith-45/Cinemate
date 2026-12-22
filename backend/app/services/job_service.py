"""Background job execution & maintenance runner (Phase 6.1)."""

from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta
from typing import Any

from flask import Flask
from pymongo import ReturnDocument

from app.extensions import mongo
from app.models import SYSTEM_SETTINGS_COLLECTION
from app.models.app_cache_model import APP_CACHE_COLLECTION
from app.models.background_job_model import (
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    list_jobs,
    recover_stale_running_jobs,
)
from app.models.movie_cache_model import MOVIE_CACHE_COLLECTION
from app.models.quiz_room_model import QUIZ_ROOMS_COLLECTION
from app.models.user_model import utc_now
from app.services import ai_gist_service, taste_profile_service

logger = logging.getLogger(__name__)


def run_expired_quiz_cleanup() -> dict[str, Any]:
    """Cancel expired lobby quiz rooms in bulk."""
    db = mongo.get_db()
    now = utc_now()
    res = db[QUIZ_ROOMS_COLLECTION].update_many(
        {"status": "lobby", "expires_at": {"$lte": now}},
        {"$set": {"status": "cancelled", "cancel_reason": "expired", "updated_at": now}},
    )
    return {"expired_rooms_cancelled": int(res.modified_count)}


def run_cache_cleanup() -> dict[str, Any]:
    """Remove expired entries from movie_cache and app_cache explicitly."""
    db = mongo.get_db()
    now = utc_now()
    r1 = db[MOVIE_CACHE_COLLECTION].delete_many({"expires_at": {"$lte": now}})
    r2 = db[APP_CACHE_COLLECTION].delete_many({"expires_at": {"$lte": now}})
    return {
        "movie_cache_deleted": int(r1.deleted_count),
        "app_cache_deleted": int(r2.deleted_count),
    }


def run_spotlight_prewarm(*, region: str = "IN") -> dict[str, Any]:
    """Pre-warm the theatrical spotlight cache idempotently (no-op when cache is warm)."""
    from app.services import recommendation_service

    res = recommendation_service.get_theatrical_spotlight(region=region, use_cache=True)
    return {
        "region": region,
        "candidates_count": len(res.get("candidates") or []),
        "now_showing": bool(res.get("now_showing")),
    }


def process_next_job() -> dict[str, Any] | None:
    """Claim and execute one pending background job with retry & failure handling."""
    job = claim_next_job()
    if not job:
        return None
    job_id = job["_id"]
    jtype = job.get("job_type", "")
    payload = job.get("payload") or {}
    try:
        if jtype == "expired_quiz_cleanup":
            res = run_expired_quiz_cleanup()
        elif jtype == "cache_cleanup":
            res = run_cache_cleanup()
        elif jtype == "taste_recalculate":
            uid = payload.get("user_id")
            prof = taste_profile_service.recalculate_taste_profile(uid)
            res = {"user_id": str(uid), "confidence": prof.get("confidence", 0.0)}
        elif jtype == "gist_regenerate":
            uid = payload.get("user_id")
            gdoc = ai_gist_service.get_or_generate_gist(uid, force_regenerate=True)
            res = {"user_id": str(uid), "version": gdoc.get("version", 1)}
        elif jtype == "spotlight_prewarm":
            res = run_spotlight_prewarm(region=str(payload.get("region") or "IN"))
        else:
            raise ValueError(f"Unsupported job_type: {jtype}")
        return complete_job(job_id, result=res)
    except Exception as exc:
        logger.warning(
            "Background job execution failed",
            extra={"job_id": str(job_id), "job_type": jtype, "error_type": type(exc).__name__},
        )
        return fail_job(job_id, error_message=f"{type(exc).__name__}: {exc}")


def run_maintenance_jobs() -> dict[str, Any]:
    """Recover stale jobs, enqueue maintenance tasks idempotently, and drain pending queue (bounded)."""
    recovered = recover_stale_running_jobs()
    enqueue_job(job_type="expired_quiz_cleanup", idempotency_key="maint:expired_quiz_cleanup")
    enqueue_job(job_type="cache_cleanup", idempotency_key="maint:cache_cleanup")
    enqueue_job(job_type="spotlight_prewarm", idempotency_key="maint:spotlight_prewarm")

    processed = []
    for _ in range(10):
        done = process_next_job()
        if not done:
            break
        processed.append(done)
    return {"recovered": recovered, "processed": processed, "recent_jobs": list_jobs(limit=15)}


def _acquire_maintenance_lease(*, lease_seconds: int = 300) -> bool:
    """Acquire a distributed MongoDB lease so multiple workers do not run maintenance simultaneously."""
    db = mongo.get_db()
    now = utc_now()
    res = db[SYSTEM_SETTINGS_COLLECTION].find_one_and_update(
        {
            "_id": "maintenance_lease",
            "$or": [{"expires_at": {"$lte": now}}, {"expires_at": {"$exists": False}}],
        },
        {"$set": {"expires_at": now + timedelta(seconds=lease_seconds), "updated_at": now}},
        upsert=False,
        return_document=ReturnDocument.AFTER,
    )
    if res is not None:
        return True
    try:
        db[SYSTEM_SETTINGS_COLLECTION].insert_one(
            {"_id": "maintenance_lease", "expires_at": now + timedelta(seconds=lease_seconds), "updated_at": now}
        )
        return True
    except Exception:
        return False


def run_worker_tick() -> dict[str, Any]:
    """Execute one non-blocking worker cycle (pending queue + leased periodic maintenance)."""
    recovered = recover_stale_running_jobs()
    processed = []
    for _ in range(10):
        done = process_next_job()
        if not done:
            break
        processed.append(done)
    maintenance_ran = False
    if _acquire_maintenance_lease():
        maint = run_maintenance_jobs()
        processed.extend(maint.get("processed") or [])
        maintenance_ran = True
    return {"recovered": recovered, "processed_count": len(processed), "maintenance_ran": maintenance_ran}


_worker_started = False
_worker_lock = threading.Lock()


def start_background_worker(app: Flask, *, interval_seconds: int = 60) -> bool:
    """Start an in-process daemon worker thread for production deployments without a separate worker dyno."""
    global _worker_started
    if app.config.get("TESTING"):
        return False
    with _worker_lock:
        if _worker_started:
            return False
        _worker_started = True

    stop_event = threading.Event()
    app.extensions["background_worker_stop"] = stop_event

    def _loop() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                with app.app_context():
                    run_worker_tick()
            except Exception as exc:
                logger.warning("Background worker tick failed", extra={"error_type": type(exc).__name__})

    t = threading.Thread(target=_loop, name="cinemate-bg-worker", daemon=True)
    t.start()
    logger.info("CineMate background job worker started", extra={"interval_seconds": interval_seconds})
    return True
