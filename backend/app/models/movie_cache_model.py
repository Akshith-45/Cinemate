"""MongoDB movie_cache collection schema, TTL/unique indexes, and cache operations."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import has_app_context, current_app
from pymongo import ASCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError, ValidationError

logger = logging.getLogger(__name__)

MOVIE_CACHE_COLLECTION = "movie_cache"

_SENSITIVE_PARAM_KEYS: frozenset[str] = frozenset(
    {
        "api_key",
        "access_token",
        "tmdb_access_token",
        "authorization",
        "token",
        "secret",
        "password",
    }
)


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _sanitize_query_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Return a clean copy of query_params stripped of any token/secret keys."""
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise ValidationError(errors={"query_params": "query_params must be a dictionary."})

    cleaned: dict[str, Any] = {}
    for key, value in params.items():
        if not isinstance(key, str):
            continue
        if key.strip().lower() in _SENSITIVE_PARAM_KEYS:
            continue
        if isinstance(value, dict):
            cleaned[key] = _sanitize_query_params(value)
        else:
            cleaned[key] = value
    return cleaned


def _validate_cache_key(cache_key: Any) -> str:
    if not isinstance(cache_key, str) or not cache_key.strip():
        raise ValidationError(errors={"cache_key": "cache_key must be a non-empty string."})
    return cache_key.strip()


def _serialize_cache_doc(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "cache_key": doc["cache_key"],
        "endpoint": doc["endpoint"],
        "query_params": doc.get("query_params", {}),
        "response_data": doc["response_data"],
        "created_at": _as_utc(doc["created_at"]),
        "expires_at": _as_utc(doc["expires_at"]),
    }


def _create_movie_cache_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[MOVIE_CACHE_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("cache_key", ASCENDING)],
                    unique=True,
                    name="uq_movie_cache_key",
                ),
                IndexModel(
                    [("expires_at", ASCENDING)],
                    expireAfterSeconds=0,
                    name="ttl_movie_cache_expires_at",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure movie_cache indexes",
            extra={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to initialize movie cache indexes.",
            details={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc


def ensure_movie_cache_indexes(db: Database[Any] | None = None) -> None:
    """Create unique cache_key and TTL expires_at indexes idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "movie_cache", _create_movie_cache_indexes)


def get_cached_response(
    cache_key: str,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve a non-expired cached TMDB response by cache_key."""
    normalized_key = _validate_cache_key(cache_key)
    target_db = _resolve_db(db)

    try:
        doc = target_db[MOVIE_CACHE_COLLECTION].find_one({"cache_key": normalized_key})
    except PyMongoError as exc:
        logger.error(
            "Failed to read movie cache entry",
            extra={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to query movie cache.",
            details={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    if not doc:
        return None

    raw_expires_at = doc.get("expires_at")
    raw_created_at = doc.get("created_at")
    if (
        not isinstance(raw_expires_at, datetime)
        or not isinstance(raw_created_at, datetime)
        or "response_data" not in doc
    ):
        logger.warning(
            "Purging malformed movie cache entry",
            extra={"collection": MOVIE_CACHE_COLLECTION, "cache_key": normalized_key},
        )
        try:
            target_db[MOVIE_CACHE_COLLECTION].delete_one({"_id": doc["_id"]})
        except PyMongoError:
            pass
        return None

    expires_at = _as_utc(raw_expires_at)
    if expires_at <= utc_now():
        try:
            target_db[MOVIE_CACHE_COLLECTION].delete_one({"_id": doc["_id"]})
        except PyMongoError as exc:
            logger.warning(
                "Failed to purge expired movie cache entry",
                extra={
                    "collection": MOVIE_CACHE_COLLECTION,
                    "error_type": type(exc).__name__,
                },
            )
        return None

    return _serialize_cache_doc(doc)


def upsert_cache_entry(
    *,
    cache_key: str,
    endpoint: str,
    query_params: dict[str, Any] | None = None,
    response_data: dict[str, Any] | list[Any],
    ttl_seconds: int | None = None,
    expires_at: datetime | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Insert or update a movie cache document with an explicit or TTL-based expiry."""
    normalized_key = _validate_cache_key(cache_key)
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValidationError(errors={"endpoint": "endpoint must be a non-empty string."})
    if not isinstance(response_data, (dict, list)):
        raise ValidationError(
            errors={"response_data": "response_data must be a JSON object or array."}
        )

    cleaned_params = _sanitize_query_params(query_params)
    now = utc_now()

    if expires_at is not None:
        resolved_expires_at = _as_utc(expires_at)
    else:
        if ttl_seconds is None:
            ttl_seconds = (
                int(current_app.config.get("TMDB_CACHE_TTL", 3600))
                if has_app_context()
                else 3600
            )
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or ttl_seconds <= 0:
            raise ValidationError(
                errors={"ttl_seconds": "ttl_seconds must be a positive integer."}
            )
        resolved_expires_at = now + timedelta(seconds=ttl_seconds)

    target_db = _resolve_db(db)
    ensure_movie_cache_indexes(target_db)

    try:
        updated = target_db[MOVIE_CACHE_COLLECTION].find_one_and_update(
            {"cache_key": normalized_key},
            {
                "$set": {
                    "cache_key": normalized_key,
                    "endpoint": endpoint.strip(),
                    "query_params": cleaned_params,
                    "response_data": response_data,
                    "expires_at": resolved_expires_at,
                },
                "$setOnInsert": {
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to upsert movie cache entry",
            extra={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to persist movie cache entry.",
            details={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    if updated is None:
        return {
            "id": "",
            "cache_key": normalized_key,
            "endpoint": endpoint.strip(),
            "query_params": cleaned_params,
            "response_data": response_data,
            "created_at": now,
            "expires_at": resolved_expires_at,
        }

    return _serialize_cache_doc(updated)


def delete_cache_entry(
    cache_key: str,
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Delete an individual movie cache entry by cache_key."""
    normalized_key = _validate_cache_key(cache_key)
    target_db = _resolve_db(db)

    try:
        result = target_db[MOVIE_CACHE_COLLECTION].delete_one({"cache_key": normalized_key})
    except PyMongoError as exc:
        logger.error(
            "Failed to delete movie cache entry",
            extra={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        )
        raise DatabaseConnectionError(
            message="Unable to delete movie cache entry.",
            details={
                "collection": MOVIE_CACHE_COLLECTION,
                "error_type": type(exc).__name__,
            },
        ) from exc

    return result.deleted_count > 0
