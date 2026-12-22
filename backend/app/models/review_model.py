"""MongoDB reviews collection model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import ConflictError, DatabaseConnectionError, NotFoundError, ValidationError
from app.utils.validators import (
    validate_media_type,
    validate_movie_snapshot,
    validate_number_range,
    validate_object_id,
    validate_review_body,
    validate_review_title,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

REVIEWS_COLLECTION = "reviews"
REVIEW_LIKES_COLLECTION = "review_likes"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _active_lock_key(user_id: Any, media_type: str, tmdb_id: int) -> str:
    return f"{user_id}:{media_type}:{tmdb_id}"


def _serialize_review(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "media_type": doc["media_type"],
        "title": doc.get("title", ""),
        "body": doc["body"],
        "contains_spoilers": bool(doc.get("contains_spoilers", False)),
        "verdict_id": doc.get("verdict_id"),
        "movie_snapshot": doc.get("movie_snapshot") or {},
        "likes_count": int(doc.get("likes_count", 0)),
        "status": doc.get("status", "active"),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_review_indexes(db: Database[Any] | None = None) -> None:
    """Create query and active-review uniqueness indexes on reviews idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "reviews", _create_review_indexes)
    ensure_review_likes_indexes(target_db)


def _create_review_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[REVIEWS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [
                        ("user_id", ASCENDING),
                        ("media_type", ASCENDING),
                        ("tmdb_id", ASCENDING),
                        ("status", ASCENDING),
                    ],
                    name="idx_reviews_user_media_status",
                ),
                IndexModel(
                    [
                        ("tmdb_id", ASCENDING),
                        ("media_type", ASCENDING),
                        ("created_at", DESCENDING),
                    ],
                    name="idx_reviews_media_created",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_reviews_user_created",
                ),
                IndexModel(
                    [("active_lock_key", ASCENDING)],
                    unique=True,
                    sparse=True,
                    name="uq_reviews_active_lock",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure reviews indexes",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize review indexes.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def ensure_review_likes_indexes(db: Database[Any] | None = None) -> None:
    """Create unique and query indexes on review_likes idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "review_likes", _create_review_likes_indexes)


def _create_review_likes_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[REVIEW_LIKES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING), ("review_id", ASCENDING)],
                    unique=True,
                    name="uq_review_likes_user_review",
                ),
                IndexModel(
                    [("review_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_review_likes_review_created",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure review_likes indexes",
            extra={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize review like indexes.",
            details={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def create_review(
    *,
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    title: Any = "",
    body: Any,
    contains_spoilers: bool = False,
    verdict_id: str | None = None,
    movie_snapshot: dict[str, Any] | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create a single active review per user per media item (allowing replacement after removal)."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    cleaned_title = validate_review_title(title, required=False)
    cleaned_body = validate_review_body(body)
    if not isinstance(contains_spoilers, bool):
        raise ValidationError(errors={"contains_spoilers": "contains_spoilers must be a boolean."})
    cleaned_snapshot = validate_movie_snapshot(movie_snapshot) if movie_snapshot else {}

    target_db = _resolve_db(db)
    ensure_review_indexes(target_db)

    now = utc_now()
    lock_key = _active_lock_key(uid, mtype, tid)
    doc: dict[str, Any] = {
        "user_id": uid,
        "tmdb_id": tid,
        "media_type": mtype,
        "title": cleaned_title,
        "body": cleaned_body,
        "contains_spoilers": contains_spoilers,
        "verdict_id": verdict_id,
        "movie_snapshot": cleaned_snapshot,
        "likes_count": 0,
        "status": "active",
        "active_lock_key": lock_key,
        "created_at": now,
        "updated_at": now,
    }

    try:
        existing = target_db[REVIEWS_COLLECTION].find_one(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid, "status": "active"},
            {"_id": 1},
        )
        if existing:
            raise ConflictError(
                message="You already have an active review for this item.",
                code="DUPLICATE_ACTIVE_REVIEW",
                errors={"review": "An active review already exists for this media item."},
            )

        res = target_db[REVIEWS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="You already have an active review for this item.",
            code="DUPLICATE_ACTIVE_REVIEW",
            errors={"review": "An active review already exists for this media item."},
        ) from exc
    except PyMongoError as exc:
        logger.error(
            "Failed to create review",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_review(doc)


def get_review_by_id(
    review_id: Any,
    *,
    include_removed: bool = False,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch a single review by ObjectId."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    query: dict[str, Any] = {"_id": rid}
    if not include_removed:
        query["status"] = "active"

    target_db = _resolve_db(db)
    try:
        doc = target_db[REVIEWS_COLLECTION].find_one(query)
    except PyMongoError as exc:
        logger.error(
            "Failed to read review",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_review(doc) if doc else None


def get_active_user_review(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch a user's active review for a specific movie/TV item."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    target_db = _resolve_db(db)

    try:
        doc = target_db[REVIEWS_COLLECTION].find_one(
            {"user_id": uid, "media_type": mtype, "tmdb_id": tid, "status": "active"}
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to read user active review",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read user review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_review(doc) if doc else None


_UNSET = object()


def update_review(
    review_id: Any,
    *,
    title: Any = None,
    body: Any = None,
    contains_spoilers: bool | None = None,
    verdict_id: Any = _UNSET,
    movie_snapshot: dict[str, Any] | None = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Update an active review's title, body, spoiler flag, or verdict."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    updates: dict[str, Any] = {}
    if title is not None:
        updates["title"] = validate_review_title(title, required=False)
    if body is not None:
        updates["body"] = validate_review_body(body)
    if contains_spoilers is not None:
        if not isinstance(contains_spoilers, bool):
            raise ValidationError(
                errors={"contains_spoilers": "contains_spoilers must be a boolean."}
            )
        updates["contains_spoilers"] = contains_spoilers
    if verdict_id is not _UNSET:
        updates["verdict_id"] = verdict_id
    if movie_snapshot is not None:
        updates["movie_snapshot"] = validate_movie_snapshot(movie_snapshot)

    if not updates:
        raise ValidationError(errors={"review": "Provide at least one review field to update."})

    updates["updated_at"] = utc_now()
    target_db = _resolve_db(db)

    try:
        updated = target_db[REVIEWS_COLLECTION].find_one_and_update(
            {"_id": rid, "status": "active"},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to update review",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to update review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not updated:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    return _serialize_review(updated)


def remove_review(
    review_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Soft-remove a review and release its active uniqueness lock for replacement."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    target_db = _resolve_db(db)

    try:
        removed = target_db[REVIEWS_COLLECTION].find_one_and_update(
            {"_id": rid, "status": "active"},
            {
                "$set": {
                    "status": "removed",
                    "updated_at": utc_now(),
                },
                "$unset": {
                    "active_lock_key": "",
                },
            },
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to remove review",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to remove review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not removed:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    return _serialize_review(removed)


def list_reviews(
    *,
    user_id: Any = None,
    tmdb_id: Any = None,
    media_type: Any = None,
    search: str | None = None,
    include_removed: bool = False,
    limit: int = 20,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """List reviews filtered by user, media item, or search text sorted newest-first."""
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=100, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )

    query: dict[str, Any] = {}
    if user_id is not None:
        query["user_id"] = validate_object_id(
            str(user_id) if not isinstance(user_id, str) else user_id,
            "user_id",
        )
    if tmdb_id is not None:
        query["tmdb_id"] = validate_tmdb_id(tmdb_id, "tmdb_id")
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")
    if not include_removed:
        query["status"] = "active"
    if isinstance(search, str) and search.strip():
        escaped = re.escape(search.strip()[:100])
        regex_filter = {"$regex": escaped, "$options": "i"}
        query["$or"] = [
            {"title": regex_filter},
            {"body": regex_filter},
            {"movie_snapshot.title": regex_filter},
        ]

    target_db = _resolve_db(db)
    try:
        cursor = (
            target_db[REVIEWS_COLLECTION]
            .find(query)
            .sort("created_at", DESCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_review(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list reviews",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to query reviews.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def count_reviews(
    *,
    user_id: Any = None,
    tmdb_id: Any = None,
    media_type: Any = None,
    search: str | None = None,
    include_removed: bool = False,
    db: Database[Any] | None = None,
) -> int:
    """Count reviews matching the given filters."""
    query: dict[str, Any] = {}
    if user_id is not None:
        query["user_id"] = validate_object_id(
            str(user_id) if not isinstance(user_id, str) else user_id,
            "user_id",
        )
    if tmdb_id is not None:
        query["tmdb_id"] = validate_tmdb_id(tmdb_id, "tmdb_id")
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")
    if not include_removed:
        query["status"] = "active"
    if isinstance(search, str) and search.strip():
        escaped = re.escape(search.strip()[:100])
        regex_filter = {"$regex": escaped, "$options": "i"}
        query["$or"] = [
            {"title": regex_filter},
            {"body": regex_filter},
            {"movie_snapshot.title": regex_filter},
        ]

    target_db = _resolve_db(db)
    try:
        return int(target_db[REVIEWS_COLLECTION].count_documents(query))
    except PyMongoError as exc:
        logger.error(
            "Failed to count reviews",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to count reviews.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def like_review_record(
    review_id: Any,
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Record a unique like on an active review idempotently without duplicate counts."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_review_likes_indexes(target_db)

    try:
        review_doc = target_db[REVIEWS_COLLECTION].find_one({"_id": rid, "status": "active"})
    except PyMongoError as exc:
        logger.error(
            "Failed to verify review before like",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to verify review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not review_doc:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")

    inserted_like = False
    try:
        target_db[REVIEW_LIKES_COLLECTION].insert_one(
            {"user_id": uid, "review_id": rid, "created_at": utc_now()}
        )
        inserted_like = True
    except DuplicateKeyError:
        return {
            "review_id": str(rid),
            "liked": True,
            "already_liked": True,
            "likes_count": int(review_doc.get("likes_count", 0)),
        }
    except PyMongoError as exc:
        logger.error(
            "Failed to persist review like",
            extra={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to like review.",
            details={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    try:
        updated = target_db[REVIEWS_COLLECTION].find_one_and_update(
            {"_id": rid, "status": "active"},
            {"$inc": {"likes_count": 1}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        if inserted_like:
            try:
                target_db[REVIEW_LIKES_COLLECTION].delete_one({"user_id": uid, "review_id": rid})
            except PyMongoError:
                pass
        logger.error(
            "Failed to update review likes_count",
            extra={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to update review like count.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not updated:
        try:
            target_db[REVIEW_LIKES_COLLECTION].delete_one({"user_id": uid, "review_id": rid})
        except PyMongoError:
            pass
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")

    return {
        "review_id": str(rid),
        "liked": True,
        "already_liked": False,
        "likes_count": int(updated.get("likes_count", 0)),
    }


def unlike_review_record(
    review_id: Any,
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Remove a user's review like idempotently without decrementing below zero."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)

    try:
        review_doc = target_db[REVIEWS_COLLECTION].find_one({"_id": rid, "status": "active"})
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to verify review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not review_doc:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")

    try:
        deleted = target_db[REVIEW_LIKES_COLLECTION].delete_one({"user_id": uid, "review_id": rid})
        if deleted.deleted_count == 0:
            return {
                "review_id": str(rid),
                "liked": False,
                "likes_count": max(0, int(review_doc.get("likes_count", 0))),
            }

        updated = target_db[REVIEWS_COLLECTION].find_one_and_update(
            {"_id": rid, "status": "active", "likes_count": {"$gt": 0}},
            {"$inc": {"likes_count": -1}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            updated = target_db[REVIEWS_COLLECTION].find_one({"_id": rid, "status": "active"})
    except PyMongoError as exc:
        logger.error(
            "Failed to unlike review",
            extra={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to unlike review.",
            details={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return {
        "review_id": str(rid),
        "liked": False,
        "likes_count": max(0, int((updated or {}).get("likes_count", 0))),
    }


def get_user_liked_review_ids(
    user_id: Any,
    review_ids: list[str],
    *,
    db: Database[Any] | None = None,
) -> set[str]:
    """Return the subset of review IDs currently liked by the given user."""
    if not user_id or not review_ids:
        return set()
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    oids = [validate_object_id(rid, "review_id") for rid in review_ids]
    target_db = _resolve_db(db)
    try:
        cursor = target_db[REVIEW_LIKES_COLLECTION].find(
            {"user_id": uid, "review_id": {"$in": oids}},
            {"review_id": 1},
        )
        return {str(doc["review_id"]) for doc in cursor}
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to read review like state.",
            details={"collection": REVIEW_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
