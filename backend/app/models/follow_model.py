"""MongoDB user_follows collection model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, ConflictError, ValidationError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

USER_FOLLOWS_COLLECTION = "user_follows"
FOLLOW_REQUESTS_COLLECTION = "follow_requests"


def ensure_follow_indexes(db: Database[Any]) -> None:
    """Create unique and query indexes on user_follows and follow_requests (idempotent)."""
    db[USER_FOLLOWS_COLLECTION].create_indexes(
        [
            IndexModel(
                [("follower_id", ASCENDING), ("following_id", ASCENDING)],
                unique=True,
                name="uq_follows_pair",
            ),
            IndexModel(
                [("following_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_follows_following_created",
            ),
            IndexModel(
                [("follower_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_follows_follower_created",
            ),
        ]
    )
    db[FOLLOW_REQUESTS_COLLECTION].create_indexes(
        [
            IndexModel(
                [("requester_id", ASCENDING), ("target_user_id", ASCENDING)],
                unique=True,
                name="uq_follow_requests_pair",
            ),
            IndexModel(
                [("target_user_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_follow_requests_target_status",
            ),
        ]
    )


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def create_follow_record(follower_id: ObjectId | str, following_id: ObjectId | str) -> dict[str, Any]:
    """Create a follow edge; blocks self-follow and duplicates."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    t_oid = _coerce_oid(following_id, "following_id")
    if f_oid == t_oid:
        raise ValidationError(
            message="You cannot follow yourself.",
            errors={"target_user_id": "Self-follow is not allowed."},
        )

    now = utc_now()
    doc = {
        "follower_id": f_oid,
        "following_id": t_oid,
        "created_at": now,
    }
    try:
        db = mongo.get_db()
        ensure_follow_indexes(db)
        res = db[USER_FOLLOWS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="You are already following this user.",
            code="ALREADY_FOLLOWING",
        ) from exc
    except PyMongoError as exc:
        logger.warning("Failed to create follow record", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to follow user.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def delete_follow_record(follower_id: ObjectId | str, following_id: ObjectId | str) -> bool:
    """Remove a follow edge."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    t_oid = _coerce_oid(following_id, "following_id")
    try:
        db = mongo.get_db()
        res = db[USER_FOLLOWS_COLLECTION].delete_one({"follower_id": f_oid, "following_id": t_oid})
        return res.deleted_count > 0
    except PyMongoError as exc:
        logger.warning("Failed to delete follow record", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to unfollow user.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def is_following_user(follower_id: ObjectId | str, following_id: ObjectId | str) -> bool:
    """Check whether follower_id follows following_id."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    t_oid = _coerce_oid(following_id, "following_id")
    if f_oid == t_oid:
        return False
    try:
        db = mongo.get_db()
        return db[USER_FOLLOWS_COLLECTION].find_one({"follower_id": f_oid, "following_id": t_oid}, {"_id": 1}) is not None
    except PyMongoError as exc:
        logger.warning("Failed to check follow state", extra={"error_type": type(exc).__name__})
        return False


def count_follow_stats(user_id: ObjectId | str) -> dict[str, int]:
    """Return followers_count and following_count for a user."""
    uid = _coerce_oid(user_id, "user_id")
    try:
        db = mongo.get_db()
        followers_count = db[USER_FOLLOWS_COLLECTION].count_documents({"following_id": uid})
        following_count = db[USER_FOLLOWS_COLLECTION].count_documents({"follower_id": uid})
        return {"followers_count": int(followers_count), "following_count": int(following_count)}
    except PyMongoError as exc:
        logger.warning("Failed to count follow stats", extra={"error_type": type(exc).__name__})
        return {"followers_count": 0, "following_count": 0}


def list_following_user_ids(follower_id: ObjectId | str) -> list[ObjectId]:
    """Return all user ObjectIds followed by follower_id."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    try:
        db = mongo.get_db()
        cursor = db[USER_FOLLOWS_COLLECTION].find({"follower_id": f_oid}, {"following_id": 1})
        return [doc["following_id"] for doc in cursor]
    except PyMongoError as exc:
        logger.warning("Failed to list following IDs", extra={"error_type": type(exc).__name__})
        return []


def create_follow_request_record(requester_id: ObjectId | str, target_user_id: ObjectId | str) -> dict[str, Any]:
    """Create a pending follow request for a private account; blocks self-request and duplicates."""
    r_oid = _coerce_oid(requester_id, "requester_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    if r_oid == t_oid:
        raise ValidationError(
            message="You cannot follow yourself.",
            errors={"target_user_id": "Self-follow is not allowed."},
        )

    db = mongo.get_db()
    ensure_follow_indexes(db)
    if db[USER_FOLLOWS_COLLECTION].find_one({"follower_id": r_oid, "following_id": t_oid}, {"_id": 1}):
        raise ConflictError(message="You are already following this user.", code="ALREADY_FOLLOWING")

    now = utc_now()
    doc = {
        "requester_id": r_oid,
        "target_user_id": t_oid,
        "status": "pending",
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = db[FOLLOW_REQUESTS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="Follow request is already pending.",
            code="FOLLOW_REQUEST_ALREADY_PENDING",
        ) from exc


def cancel_follow_request_record(requester_id: ObjectId | str, target_user_id: ObjectId | str) -> bool:
    """Cancel an outgoing pending follow request."""
    r_oid = _coerce_oid(requester_id, "requester_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    db = mongo.get_db()
    ensure_follow_indexes(db)
    res = db[FOLLOW_REQUESTS_COLLECTION].delete_one({"requester_id": r_oid, "target_user_id": t_oid, "status": "pending"})
    return res.deleted_count > 0


def get_follow_request_status(requester_id: ObjectId | str, target_user_id: ObjectId | str) -> str | None:
    """Return 'pending' if requester has an outgoing follow request to target, else None."""
    r_oid = _coerce_oid(requester_id, "requester_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    if r_oid == t_oid:
        return None
    db = mongo.get_db()
    doc = db[FOLLOW_REQUESTS_COLLECTION].find_one(
        {"requester_id": r_oid, "target_user_id": t_oid, "status": "pending"},
        {"status": 1},
    )
    return "pending" if doc else None


def list_outgoing_follow_request_target_ids(requester_id: ObjectId | str) -> set[str]:
    """Return target user string IDs for all pending outgoing follow requests."""
    r_oid = _coerce_oid(requester_id, "requester_id")
    db = mongo.get_db()
    cursor = db[FOLLOW_REQUESTS_COLLECTION].find(
        {"requester_id": r_oid, "status": "pending"},
        {"target_user_id": 1},
    )
    return {str(doc["target_user_id"]) for doc in cursor}


def list_incoming_follow_request_records(
    target_user_id: ObjectId | str,
    *,
    skip: int = 0,
    limit: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """Return paginated incoming pending follow requests for target_user_id."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    db = mongo.get_db()
    ensure_follow_indexes(db)
    query = {"target_user_id": t_oid, "status": "pending"}
    total = int(db[FOLLOW_REQUESTS_COLLECTION].count_documents(query))
    rows = list(
        db[FOLLOW_REQUESTS_COLLECTION]
        .find(query)
        .sort([("created_at", DESCENDING)])
        .skip(skip)
        .limit(limit)
    )
    return rows, total


def accept_follow_request_record(target_user_id: ObjectId | str, requester_id: ObjectId | str) -> bool:
    """Atomically accept a pending follow request into user_follows."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    r_oid = _coerce_oid(requester_id, "requester_id")
    db = mongo.get_db()
    ensure_follow_indexes(db)
    deleted = db[FOLLOW_REQUESTS_COLLECTION].find_one_and_delete(
        {"target_user_id": t_oid, "requester_id": r_oid, "status": "pending"}
    )
    if not deleted:
        return False
    try:
        create_follow_record(r_oid, t_oid)
    except ConflictError:
        pass
    return True


def decline_follow_request_record(target_user_id: ObjectId | str, requester_id: ObjectId | str) -> bool:
    """Decline and remove a pending follow request without creating a follow edge."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    r_oid = _coerce_oid(requester_id, "requester_id")
    db = mongo.get_db()
    ensure_follow_indexes(db)
    res = db[FOLLOW_REQUESTS_COLLECTION].delete_one(
        {"target_user_id": t_oid, "requester_id": r_oid, "status": "pending"}
    )
    return res.deleted_count > 0


def auto_accept_pending_requests_for_target(target_user_id: ObjectId | str) -> int:
    """Auto-accept pending follow requests when a private account switches to public."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    db = mongo.get_db()
    ensure_follow_indexes(db)
    rows = list(db[FOLLOW_REQUESTS_COLLECTION].find({"target_user_id": t_oid, "status": "pending"}))
    accepted = 0
    for row in rows:
        if accept_follow_request_record(t_oid, row["requester_id"]):
            accepted += 1
    return accepted
