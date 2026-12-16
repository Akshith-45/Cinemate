"""MongoDB review_comments and comment_likes collection models, indexes, and CRUD operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.review_model import REVIEWS_COLLECTION
from app.models.user_model import utc_now
from app.utils.errors import DatabaseConnectionError, NotFoundError, ValidationError
from app.utils.validators import validate_comment_body, validate_number_range, validate_object_id

logger = logging.getLogger(__name__)

REVIEW_COMMENTS_COLLECTION = "review_comments"
COMMENT_LIKES_COLLECTION = "comment_likes"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_comment(doc: dict[str, Any]) -> dict[str, Any]:
    parent_id = doc.get("parent_comment_id")
    return {
        "id": str(doc["_id"]),
        "review_id": str(doc["review_id"]),
        "user_id": str(doc["user_id"]),
        "parent_comment_id": str(parent_id) if parent_id is not None else None,
        "body": doc["body"],
        "likes_count": max(0, int(doc.get("likes_count", 0))),
        "status": doc.get("status", "active"),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_review_comment_indexes(db: Database[Any] | None = None) -> None:
    """Create indexes on review_comments and comment_likes idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[REVIEW_COMMENTS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [
                        ("review_id", ASCENDING),
                        ("status", ASCENDING),
                        ("parent_comment_id", ASCENDING),
                        ("created_at", ASCENDING),
                    ],
                    name="idx_review_comments_review_parent_created",
                ),
                IndexModel(
                    [
                        ("parent_comment_id", ASCENDING),
                        ("status", ASCENDING),
                        ("created_at", ASCENDING),
                    ],
                    name="idx_review_comments_parent_status_created",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_review_comments_user_created",
                ),
            ]
        )
        target_db[COMMENT_LIKES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("user_id", ASCENDING), ("comment_id", ASCENDING)],
                    unique=True,
                    name="uq_comment_likes_user_comment",
                ),
                IndexModel(
                    [("comment_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_comment_likes_comment_created",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure review comment indexes",
            extra={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize comment indexes.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def create_comment(
    *,
    review_id: Any,
    user_id: Any,
    body: Any,
    parent_comment_id: Any = None,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create a top-level comment or 1-level reply on an active review."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    cleaned_body = validate_comment_body(body)

    pid: ObjectId | None = None
    if parent_comment_id is not None and (
        not isinstance(parent_comment_id, str) or parent_comment_id.strip()
    ):
        pid = validate_object_id(
            str(parent_comment_id) if not isinstance(parent_comment_id, str) else parent_comment_id,
            "parent_comment_id",
        )

    target_db = _resolve_db(db)
    ensure_review_comment_indexes(target_db)

    try:
        review_doc = target_db[REVIEWS_COLLECTION].find_one({"_id": rid, "status": "active"}, {"_id": 1})
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to verify parent review.",
            details={"collection": REVIEWS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not review_doc:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")

    if pid is not None:
        try:
            parent_doc = target_db[REVIEW_COMMENTS_COLLECTION].find_one(
                {"_id": pid, "status": "active"}
            )
        except PyMongoError as exc:
            raise DatabaseConnectionError(
                message="Unable to verify parent comment.",
                details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
            ) from exc

        if not parent_doc:
            raise NotFoundError(message="Parent comment not found.", code="COMMENT_NOT_FOUND")
        if parent_doc["review_id"] != rid:
            raise ValidationError(
                errors={"parent_comment_id": "Parent comment belongs to a different review."}
            )
        if parent_doc.get("parent_comment_id") is not None:
            raise ValidationError(
                errors={"parent_comment_id": "Replies can only target top-level comments."}
            )

    now = utc_now()
    doc: dict[str, Any] = {
        "review_id": rid,
        "user_id": uid,
        "parent_comment_id": pid,
        "body": cleaned_body,
        "likes_count": 0,
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }

    try:
        res = target_db[REVIEW_COMMENTS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
    except PyMongoError as exc:
        logger.error(
            "Failed to create comment",
            extra={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_comment(doc)


def get_comment_by_id(
    comment_id: Any,
    *,
    include_removed: bool = False,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Fetch a single review comment by ObjectId."""
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    query: dict[str, Any] = {"_id": cid}
    if not include_removed:
        query["status"] = "active"

    target_db = _resolve_db(db)
    try:
        doc = target_db[REVIEW_COMMENTS_COLLECTION].find_one(query)
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to read comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_comment(doc) if doc else None


def update_comment(
    comment_id: Any,
    *,
    body: Any,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Update an active comment's body."""
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    cleaned_body = validate_comment_body(body)
    target_db = _resolve_db(db)

    try:
        updated = target_db[REVIEW_COMMENTS_COLLECTION].find_one_and_update(
            {"_id": cid, "status": "active"},
            {"$set": {"body": cleaned_body, "updated_at": utc_now()}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to update comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not updated:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")
    return _serialize_comment(updated)


def remove_comment(
    comment_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Soft-delete an active comment and any active child replies."""
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    target_db = _resolve_db(db)
    now = utc_now()

    try:
        removed = target_db[REVIEW_COMMENTS_COLLECTION].find_one_and_update(
            {"_id": cid, "status": "active"},
            {"$set": {"status": "removed", "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        if not removed:
            raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

        if removed.get("parent_comment_id") is None:
            target_db[REVIEW_COMMENTS_COLLECTION].update_many(
                {"parent_comment_id": cid, "status": "active"},
                {"$set": {"status": "removed", "updated_at": now}},
            )
    except NotFoundError:
        raise
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to remove comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return _serialize_comment(removed)


def list_top_level_comments(
    review_id: Any,
    *,
    limit: int = 20,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """List active top-level comments for a review ordered oldest-first."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=100, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )
    target_db = _resolve_db(db)

    try:
        cursor = (
            target_db[REVIEW_COMMENTS_COLLECTION]
            .find({"review_id": rid, "status": "active", "parent_comment_id": None})
            .sort("created_at", ASCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_comment(doc) for doc in cursor]
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to query comments.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def list_replies_for_parents(
    parent_comment_ids: list[str],
    *,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """Fetch all active replies belonging to the given top-level comment IDs."""
    if not parent_comment_ids:
        return []
    parent_oids = [validate_object_id(pid, "parent_comment_id") for pid in parent_comment_ids]
    target_db = _resolve_db(db)

    try:
        cursor = (
            target_db[REVIEW_COMMENTS_COLLECTION]
            .find({"parent_comment_id": {"$in": parent_oids}, "status": "active"})
            .sort("created_at", ASCENDING)
        )
        return [_serialize_comment(doc) for doc in cursor]
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to query comment replies.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def count_review_comments(
    review_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, int]:
    """Return active total and top-level comment counts for a single review."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    target_db = _resolve_db(db)
    try:
        total = target_db[REVIEW_COMMENTS_COLLECTION].count_documents(
            {"review_id": rid, "status": "active"}
        )
        top_level = target_db[REVIEW_COMMENTS_COLLECTION].count_documents(
            {"review_id": rid, "status": "active", "parent_comment_id": None}
        )
        return {"total_comments": int(total), "top_level_comments": int(top_level)}
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to count comments.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def count_comments_for_reviews(
    review_ids: list[str],
    *,
    db: Database[Any] | None = None,
) -> dict[str, int]:
    """Return active comment counts keyed by review ID for a batch of reviews."""
    if not review_ids:
        return {}
    oids = [validate_object_id(rid, "review_id") for rid in review_ids]
    target_db = _resolve_db(db)
    try:
        pipeline = [
            {"$match": {"review_id": {"$in": oids}, "status": "active"}},
            {"$group": {"_id": "$review_id", "count": {"$sum": 1}}},
        ]
        counts = {str(rid): 0 for rid in oids}
        for row in target_db[REVIEW_COMMENTS_COLLECTION].aggregate(pipeline):
            counts[str(row["_id"])] = int(row["count"])
        return counts
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to count review comments.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def like_comment_record(
    comment_id: Any,
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Record a unique like on an active comment idempotently without duplicate counts."""
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_review_comment_indexes(target_db)

    try:
        comment_doc = target_db[REVIEW_COMMENTS_COLLECTION].find_one(
            {"_id": cid, "status": "active"}
        )
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to verify comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not comment_doc:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    inserted_like = False
    try:
        target_db[COMMENT_LIKES_COLLECTION].insert_one(
            {"user_id": uid, "comment_id": cid, "created_at": utc_now()}
        )
        inserted_like = True
    except DuplicateKeyError:
        return {
            "comment_id": str(cid),
            "liked": True,
            "already_liked": True,
            "likes_count": max(0, int(comment_doc.get("likes_count", 0))),
        }
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to like comment.",
            details={"collection": COMMENT_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    try:
        updated = target_db[REVIEW_COMMENTS_COLLECTION].find_one_and_update(
            {"_id": cid, "status": "active"},
            {"$inc": {"likes_count": 1}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError as exc:
        if inserted_like:
            try:
                target_db[COMMENT_LIKES_COLLECTION].delete_one({"user_id": uid, "comment_id": cid})
            except PyMongoError:
                pass
        raise DatabaseConnectionError(
            message="Unable to update comment like count.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not updated:
        try:
            target_db[COMMENT_LIKES_COLLECTION].delete_one({"user_id": uid, "comment_id": cid})
        except PyMongoError:
            pass
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    return {
        "comment_id": str(cid),
        "liked": True,
        "already_liked": False,
        "likes_count": max(0, int(updated.get("likes_count", 0))),
    }


def unlike_comment_record(
    comment_id: Any,
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Remove a user's comment like idempotently without decrementing below zero."""
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    target_db = _resolve_db(db)

    try:
        comment_doc = target_db[REVIEW_COMMENTS_COLLECTION].find_one(
            {"_id": cid, "status": "active"}
        )
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to verify comment.",
            details={"collection": REVIEW_COMMENTS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    if not comment_doc:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    try:
        deleted = target_db[COMMENT_LIKES_COLLECTION].delete_one({"user_id": uid, "comment_id": cid})
        if deleted.deleted_count == 0:
            return {
                "comment_id": str(cid),
                "liked": False,
                "likes_count": max(0, int(comment_doc.get("likes_count", 0))),
            }

        updated = target_db[REVIEW_COMMENTS_COLLECTION].find_one_and_update(
            {"_id": cid, "status": "active", "likes_count": {"$gt": 0}},
            {"$inc": {"likes_count": -1}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            updated = target_db[REVIEW_COMMENTS_COLLECTION].find_one({"_id": cid, "status": "active"})
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to unlike comment.",
            details={"collection": COMMENT_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc

    return {
        "comment_id": str(cid),
        "liked": False,
        "likes_count": max(0, int((updated or {}).get("likes_count", 0))),
    }


def get_user_liked_comment_ids(
    user_id: Any,
    comment_ids: list[str],
    *,
    db: Database[Any] | None = None,
) -> set[str]:
    """Return the subset of comment IDs currently liked by the given user."""
    if not user_id or not comment_ids:
        return set()
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    oids = [validate_object_id(cid, "comment_id") for cid in comment_ids]
    target_db = _resolve_db(db)
    try:
        cursor = target_db[COMMENT_LIKES_COLLECTION].find(
            {"user_id": uid, "comment_id": {"$in": oids}},
            {"comment_id": 1},
        )
        return {str(doc["comment_id"]) for doc in cursor}
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to read comment like state.",
            details={"collection": COMMENT_LIKES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
