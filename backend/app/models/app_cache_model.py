"""Shared MongoDB TTL-backed application cache for multi-worker consistency (Phase 6.1)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now

logger = logging.getLogger(__name__)

APP_CACHE_COLLECTION = "app_cache"


def ensure_app_cache_indexes(db: Database[Any]) -> None:
    """Create unique cache_key and TTL expires_at indexes idempotently."""
    db[APP_CACHE_COLLECTION].create_indexes(
        [
            IndexModel([("cache_key", ASCENDING)], unique=True, name="uq_app_cache_key"),
            IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_app_cache_expires_at"),
            IndexModel([("namespace", ASCENDING), ("owner_id", ASCENDING)], name="idx_app_cache_ns_owner"),
        ]
    )


def get_shared_cache(cache_key: str) -> Any | None:
    """Fetch non-expired shared cache payload, returning None on miss or failure."""
    try:
        db = mongo.get_db()
        ensure_app_cache_indexes(db)
        now = utc_now()
        doc = db[APP_CACHE_COLLECTION].find_one({"cache_key": cache_key, "expires_at": {"$gt": now}})
        return doc.get("payload") if doc else None
    except PyMongoError as exc:
        logger.warning("Shared cache read failed", extra={"error_type": type(exc).__name__})
        return None


def set_shared_cache(
    cache_key: str,
    payload: Any,
    *,
    ttl_seconds: int = 300,
    namespace: str = "general",
    owner_id: str | None = None,
) -> None:
    """Upsert a shared cache entry with TTL and optional user-isolation owner_id."""
    try:
        db = mongo.get_db()
        ensure_app_cache_indexes(db)
        now = utc_now()
        update_doc = {
            "$set": {
                "cache_key": cache_key,
                "namespace": namespace,
                "owner_id": str(owner_id) if owner_id else None,
                "payload": payload,
                "updated_at": now,
                "expires_at": now + timedelta(seconds=max(1, int(ttl_seconds))),
            }
        }
        try:
            db[APP_CACHE_COLLECTION].update_one({"cache_key": cache_key}, update_doc, upsert=True)
        except DuplicateKeyError:
            db[APP_CACHE_COLLECTION].update_one({"cache_key": cache_key}, update_doc, upsert=False)
    except PyMongoError as exc:
        logger.warning("Shared cache write failed", extra={"error_type": type(exc).__name__})


def invalidate_shared_cache(*, namespace: str, owner_id: str) -> None:
    """Invalidate all shared cache entries belonging to (namespace, owner_id)."""
    try:
        db = mongo.get_db()
        db[APP_CACHE_COLLECTION].delete_many({"namespace": namespace, "owner_id": str(owner_id)})
    except PyMongoError as exc:
        logger.warning("Shared cache invalidation failed", extra={"error_type": type(exc).__name__})
