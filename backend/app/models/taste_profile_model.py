"""MongoDB user_taste_profiles collection model, indexes, and persistence operations."""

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

USER_TASTE_PROFILES_COLLECTION = "user_taste_profiles"
USER_TASTE_CONTRIBUTIONS_COLLECTION = "user_taste_contributions"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_taste_profile(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "preferred_genres": list(doc.get("preferred_genres") or []),
        "preferred_keywords": list(doc.get("preferred_keywords") or []),
        "favourite_themes": list(doc.get("favourite_themes") or []),
        "storytelling_patterns": list(doc.get("storytelling_patterns") or []),
        "preferred_tones": list(doc.get("preferred_tones") or []),
        "favourite_directors": list(doc.get("favourite_directors") or []),
        "favourite_actors": list(doc.get("favourite_actors") or []),
        "language_preferences": list(doc.get("language_preferences") or []),
        "decade_preferences": list(doc.get("decade_preferences") or []),
        "positive_preferences": dict(doc.get("positive_preferences") or {}),
        "negative_preferences": dict(doc.get("negative_preferences") or {}),
        "net_tag_scores": dict(doc.get("net_tag_scores") or {}),
        "confidence": float(doc.get("confidence", 0.0)),
        "insufficient_history": bool(doc.get("insufficient_history", True)),
        "supporting_activity": dict(doc.get("supporting_activity") or {}),
        "processed_event_ids": list(doc.get("processed_event_ids") or []),
        "processed_event_watermark": _as_utc(doc.get("processed_event_watermark")),
        "processed_event_watermark_id": doc.get("processed_event_watermark_id"),
        "item_contributions": dict(doc.get("item_contributions") or {}),
        "historical_baseline": dict(doc.get("historical_baseline") or {}),
        "revision": int(doc.get("revision", 0)),
        "ledger_pending": bool(doc.get("ledger_pending", False)),
        "last_calculated_at": _as_utc(doc.get("last_calculated_at")),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_taste_profile_indexes(db: Database[Any] | None = None) -> None:
    """Create unique user_id and updated_at indexes on user_taste_profiles idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[USER_TASTE_PROFILES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING)],
                    unique=True,
                    name="uq_user_taste_profiles_user_id",
                ),
                IndexModel(
                    [("updated_at", DESCENDING)],
                    name="idx_user_taste_profiles_updated_at",
                ),
            ]
        )
        target_db[USER_TASTE_CONTRIBUTIONS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING), ("media_type", ASCENDING), ("tmdb_id", ASCENDING)],
                    unique=True,
                    name="uq_user_taste_contribs_user_media_tmdb",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("in_baseline", ASCENDING)],
                    name="idx_user_taste_contribs_user_baseline",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure user_taste_profiles indexes",
            extra={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize taste profile indexes.",
            details={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_taste_profile(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve a user's persisted taste profile by user_id."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        doc = target_db[USER_TASTE_PROFILES_COLLECTION].find_one({"user_id": uid})
        return _serialize_taste_profile(doc) if doc else None
    except PyMongoError as exc:
        logger.error(
            "Failed to read user taste profile",
            extra={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read user taste profile.",
            details={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def upsert_taste_profile(
    user_id: Any,
    *,
    profile_data: dict[str, Any],
    expected_revision: int | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Insert or update a user's taste profile atomically without duplicates."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    if not isinstance(profile_data, dict):
        raise ValidationError(errors={"profile_data": "profile_data must be a dictionary."})

    target_db = _resolve_db(db)
    ensure_taste_profile_indexes(target_db)

    now = utc_now()
    next_revision = int(profile_data.get("revision", (expected_revision or 0) + 1))
    set_fields = {
        "preferred_genres": list(profile_data.get("preferred_genres") or []),
        "preferred_keywords": list(profile_data.get("preferred_keywords") or []),
        "favourite_themes": list(profile_data.get("favourite_themes") or []),
        "storytelling_patterns": list(profile_data.get("storytelling_patterns") or []),
        "preferred_tones": list(profile_data.get("preferred_tones") or []),
        "favourite_directors": list(profile_data.get("favourite_directors") or []),
        "favourite_actors": list(profile_data.get("favourite_actors") or []),
        "language_preferences": list(profile_data.get("language_preferences") or []),
        "decade_preferences": list(profile_data.get("decade_preferences") or []),
        "positive_preferences": dict(profile_data.get("positive_preferences") or {}),
        "negative_preferences": dict(profile_data.get("negative_preferences") or {}),
        "net_tag_scores": dict(profile_data.get("net_tag_scores") or {}),
        "confidence": float(profile_data.get("confidence", 0.0)),
        "insufficient_history": bool(profile_data.get("insufficient_history", True)),
        "supporting_activity": dict(profile_data.get("supporting_activity") or {}),
        "processed_event_ids": list(profile_data.get("processed_event_ids") or [])[-500:],
        "processed_event_watermark": _as_utc(profile_data.get("processed_event_watermark")),
        "processed_event_watermark_id": profile_data.get("processed_event_watermark_id"),
        "item_contributions": dict(profile_data.get("item_contributions") or {}),
        "historical_baseline": dict(profile_data.get("historical_baseline") or {}),
        "revision": next_revision,
        "ledger_pending": bool(profile_data.get("ledger_pending", False)),
        "last_calculated_at": _as_utc(profile_data.get("last_calculated_at")) or now,
        "updated_at": now,
    }

    query: dict[str, Any] = {"user_id": uid}
    if expected_revision is not None:
        if expected_revision == 0:
            query["$or"] = [{"revision": 0}, {"revision": {"$exists": False}}]
        else:
            query["revision"] = expected_revision

    try:
        doc = target_db[USER_TASTE_PROFILES_COLLECTION].find_one_and_update(
            query,
            {
                "$set": set_fields,
                "$setOnInsert": {
                    "user_id": uid,
                    "created_at": now,
                },
            },
            upsert=(expected_revision is None),
            return_document=ReturnDocument.AFTER,
        )
        if doc is None and expected_revision is not None:
            raise DatabaseConnectionError(
                message="Concurrent taste profile update detected.",
                details={"collection": USER_TASTE_PROFILES_COLLECTION, "conflict": True},
            )
        return _serialize_taste_profile(doc)
    except DuplicateKeyError:
        doc = target_db[USER_TASTE_PROFILES_COLLECTION].find_one({"user_id": uid})
        if doc:
            return _serialize_taste_profile(doc)
        raise DatabaseConnectionError(
            message="Duplicate user taste profile conflict.",
            details={"collection": USER_TASTE_PROFILES_COLLECTION},
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to persist user taste profile",
            extra={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to persist user taste profile.",
            details={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def clear_taste_profile_ledger_pending(
    user_id: Any,
    *,
    revision: int,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Clear ledger_pending flag after baseline ledger writes succeed for the matching revision."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        doc = target_db[USER_TASTE_PROFILES_COLLECTION].find_one_and_update(
            {"user_id": uid, "revision": int(revision)},
            {"$set": {"ledger_pending": False}},
            return_document=ReturnDocument.AFTER,
        )
        return _serialize_taste_profile(doc) if doc else None
    except PyMongoError as exc:
        logger.warning(
            "Failed to clear taste profile ledger_pending flag",
            extra={"collection": USER_TASTE_PROFILES_COLLECTION, "error_type": type(exc).__name__},
        )
        return None


def get_taste_contribution(
    user_id: Any,
    tmdb_id: int,
    media_type: str,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve one baseline-folded contribution ledger entry for reversal or update."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    try:
        doc = target_db[USER_TASTE_CONTRIBUTIONS_COLLECTION].find_one(
            {"user_id": uid, "media_type": str(media_type), "tmdb_id": int(tmdb_id)}
        )
        if not doc:
            return None
        return {
            "user_id": str(doc["user_id"]),
            "tmdb_id": int(doc["tmdb_id"]),
            "media_type": str(doc["media_type"]),
            "item_key": str(doc.get("item_key") or f"{doc['media_type']}:{doc['tmdb_id']}"),
            "in_baseline": bool(doc.get("in_baseline", True)),
            "contribution": dict(doc.get("contribution") or {}),
        }
    except PyMongoError as exc:
        logger.error(
            "Failed to read user taste contribution ledger",
            extra={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read user taste contribution ledger.",
            details={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def count_taste_contributions(
    user_id: Any,
    *,
    in_baseline: bool | None = True,
    db: Database[Any] | None = None,
) -> int:
    """Count baseline ledger rows for a user to verify historical_baseline integrity."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    query: dict[str, Any] = {"user_id": uid}
    if in_baseline is not None:
        query["in_baseline"] = bool(in_baseline)
    try:
        return int(target_db[USER_TASTE_CONTRIBUTIONS_COLLECTION].count_documents(query))
    except PyMongoError as exc:
        logger.error(
            "Failed to count user taste contribution ledger entries",
            extra={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to count user taste contribution ledger.",
            details={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def apply_taste_contribution_ledger_delta(
    user_id: Any,
    *,
    upserts: dict[str, dict[str, Any]] | None = None,
    delete_keys: list[tuple[str, int]] | None = None,
    db: Database[Any] | None = None,
) -> None:
    """Persist baseline-folded additions and remove reversed items from the contribution ledger."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_taste_profile_indexes(target_db)
    col = target_db[USER_TASTE_CONTRIBUTIONS_COLLECTION]
    now = utc_now()
    try:
        if delete_keys:
            for mtype, tid in delete_keys:
                col.delete_one({"user_id": uid, "media_type": str(mtype), "tmdb_id": int(tid)})
        if upserts:
            for item_key, contrib in upserts.items():
                mtype, tid_str = item_key.split(":", 1)
                tid = int(tid_str)
                col.update_one(
                    {"user_id": uid, "media_type": mtype, "tmdb_id": tid},
                    {
                        "$set": {
                            "item_key": item_key,
                            "in_baseline": True,
                            "contribution": dict(contrib),
                            "updated_at": now,
                        },
                        "$setOnInsert": {
                            "user_id": uid,
                            "tmdb_id": tid,
                            "media_type": mtype,
                            "created_at": now,
                        },
                    },
                    upsert=True,
                )
    except PyMongoError as exc:
        logger.error(
            "Failed to apply taste contribution ledger delta",
            extra={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to update taste contribution ledger.",
            details={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def replace_user_baseline_ledger(
    user_id: Any,
    baseline_contribs: dict[str, dict[str, Any]],
    *,
    db: Database[Any] | None = None,
) -> None:
    """Replace a user's baseline ledger entries atomically per authoritative rebuild."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_taste_profile_indexes(target_db)
    col = target_db[USER_TASTE_CONTRIBUTIONS_COLLECTION]
    now = utc_now()
    try:
        col.delete_many({"user_id": uid})
        if baseline_contribs:
            docs = []
            for item_key, contrib in baseline_contribs.items():
                mtype, tid_str = item_key.split(":", 1)
                docs.append(
                    {
                        "user_id": uid,
                        "tmdb_id": int(tid_str),
                        "media_type": mtype,
                        "item_key": item_key,
                        "in_baseline": True,
                        "contribution": dict(contrib),
                        "created_at": now,
                        "updated_at": now,
                    }
                )
            col.insert_many(docs, ordered=False)
    except PyMongoError as exc:
        logger.error(
            "Failed to replace user taste contribution ledger",
            extra={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to rebuild taste contribution ledger.",
            details={"collection": USER_TASTE_CONTRIBUTIONS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
