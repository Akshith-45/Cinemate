"""MongoDB tv_episode_progress collection model, indexes, and atomic operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import validate_object_id, validate_tmdb_id

logger = logging.getLogger(__name__)

TV_EPISODE_PROGRESS_COLLECTION = "tv_episode_progress"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _coerce_oid(value: Any, field_name: str = "user_id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(str(value), field_name)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def ensure_tv_progress_indexes(db: Database[Any] | None = None) -> None:
    """Create unique and query indexes on tv_episode_progress idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "tv_episode_progress", _create_tv_progress_indexes)


def _create_tv_progress_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[TV_EPISODE_PROGRESS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("tmdb_id", ASCENDING),
                        ("season_number", ASCENDING),
                        ("episode_number", ASCENDING),
                    ],
                    unique=True,
                    name="uq_tv_episode_progress_item",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("tmdb_id", ASCENDING), ("season_number", ASCENDING)],
                    name="idx_tv_progress_user_show",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("watched", ASCENDING), ("last_watched_at", DESCENDING)],
                    name="idx_tv_progress_user_updated",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error("Failed to create tv_episode_progress indexes", extra={"error_type": type(exc).__name__})
        raise DatabaseConnectionError(message="Unable to initialize TV progress indexes.") from exc


def serialize_episode_progress(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "season_number": int(doc["season_number"]),
        "episode_number": int(doc["episode_number"]),
        "watched": bool(doc.get("watched", False)),
        "watch_count": int(doc.get("watch_count", 0)),
        "episode_name": str(doc.get("episode_name") or ""),
        "air_date": str(doc.get("air_date") or ""),
        "show_snapshot": dict(doc.get("show_snapshot") or {}),
        "first_watched_at": _as_utc(doc.get("first_watched_at")),
        "last_watched_at": _as_utc(doc.get("last_watched_at")),
        "created_at": _as_utc(doc.get("created_at")),
        "updated_at": _as_utc(doc.get("updated_at")),
    }


def upsert_episode_progress(
    user_id: Any,
    tmdb_id: Any,
    season_number: int,
    episode_number: int,
    *,
    watched: bool = True,
    rewatch: bool = False,
    episode_name: str = "",
    air_date: str = "",
    show_snapshot: dict[str, Any] | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Atomically create or update episode progress without duplicates."""
    uid = _coerce_oid(user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    if season_number < 0 or episode_number < 1:
        raise ValidationError(message="Invalid season or episode number.")

    target_db = _resolve_db(db)
    ensure_tv_progress_indexes(target_db)
    now = utc_now()

    key = {
        "user_id": uid,
        "tmdb_id": tid,
        "season_number": int(season_number),
        "episode_number": int(episode_number),
    }

    try:
        existing = target_db[TV_EPISODE_PROGRESS_COLLECTION].find_one(key)
        set_fields: dict[str, Any] = {
            "watched": bool(watched),
            "updated_at": now,
        }
        if episode_name:
            set_fields["episode_name"] = str(episode_name)[:200]
        if air_date:
            set_fields["air_date"] = str(air_date)[:20]
        if isinstance(show_snapshot, dict) and show_snapshot:
            set_fields["show_snapshot"] = show_snapshot

        if watched:
            prev_watched = bool((existing or {}).get("watched", False))
            prev_count = int((existing or {}).get("watch_count", 0))
            if not prev_watched and prev_count == 0:
                set_fields["watch_count"] = 1
            elif rewatch:
                set_fields["watch_count"] = prev_count + 1
            else:
                set_fields["watch_count"] = max(1, prev_count)
            if not (existing or {}).get("first_watched_at"):
                set_fields["first_watched_at"] = now
            set_fields["last_watched_at"] = now

        doc = target_db[TV_EPISODE_PROGRESS_COLLECTION].find_one_and_update(
            key,
            {
                "$set": set_fields,
                "$setOnInsert": {
                    **key,
                    "created_at": now,
                    **({"watch_count": 0, "first_watched_at": None, "last_watched_at": None} if not watched else {}),
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return serialize_episode_progress(doc)
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to update TV episode progress.") from exc


def list_show_episode_progress(
    user_id: Any,
    tmdb_id: Any,
    *,
    season_number: int | None = None,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    uid = _coerce_oid(user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    target_db = _resolve_db(db)
    ensure_tv_progress_indexes(target_db)
    query: dict[str, Any] = {"user_id": uid, "tmdb_id": tid}
    if season_number is not None:
        query["season_number"] = int(season_number)
    try:
        docs = list(
            target_db[TV_EPISODE_PROGRESS_COLLECTION]
            .find(query)
            .sort([("season_number", ASCENDING), ("episode_number", ASCENDING)])
        )
        return [serialize_episode_progress(d) for d in docs]
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to read TV episode progress.") from exc


def list_user_watched_episodes(
    user_id: Any,
    *,
    limit: int = 500,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    uid = _coerce_oid(user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_tv_progress_indexes(target_db)
    try:
        docs = list(
            target_db[TV_EPISODE_PROGRESS_COLLECTION]
            .find({"user_id": uid, "watched": True})
            .sort([("last_watched_at", DESCENDING)])
            .limit(max(1, min(2000, int(limit))))
        )
        return [serialize_episode_progress(d) for d in docs]
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to read user TV progress.") from exc
