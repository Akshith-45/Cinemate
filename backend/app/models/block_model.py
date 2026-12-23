"""MongoDB user_blocks collection model, indexes, and blocking helpers."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

USER_BLOCKS_COLLECTION = "user_blocks"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _coerce_oid(value: Any, field_name: str = "user_id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(str(value), field_name)


def ensure_block_indexes(db: Database[Any] | None = None) -> None:
    """Create unique and query indexes on user_blocks idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "user_blocks", _create_block_indexes)


def _create_block_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[USER_BLOCKS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("blocker_id", ASCENDING), ("blocked_id", ASCENDING)],
                    unique=True,
                    name="uq_user_blocks_pair",
                ),
                IndexModel(
                    [("blocker_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_user_blocks_blocker",
                ),
                IndexModel(
                    [("blocked_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_user_blocks_blocked",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error("Failed to create user_blocks indexes", extra={"error_type": type(exc).__name__})
        raise DatabaseConnectionError(message="Unable to initialize user block indexes.") from exc


def create_block_record(
    blocker_id: Any,
    blocked_id: Any,
    *,
    reason: str = "",
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Create or preserve a block record between blocker_id and blocked_id."""
    b_oid = _coerce_oid(blocker_id, "blocker_id")
    t_oid = _coerce_oid(blocked_id, "blocked_id")
    if b_oid == t_oid:
        raise ValidationError(message="You cannot block yourself.")

    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    now = utc_now()
    try:
        target_db[USER_BLOCKS_COLLECTION].update_one(
            {"blocker_id": b_oid, "blocked_id": t_oid},
            {
                "$setOnInsert": {
                    "blocker_id": b_oid,
                    "blocked_id": t_oid,
                    "reason": str(reason or "").strip()[:200],
                    "created_at": now,
                },
                "$set": {"updated_at": now},
            },
            upsert=True,
        )
        doc = target_db[USER_BLOCKS_COLLECTION].find_one({"blocker_id": b_oid, "blocked_id": t_oid}) or {}
        return {
            "id": str(doc.get("_id") or ""),
            "blocker_id": str(b_oid),
            "blocked_id": str(t_oid),
            "created_at": doc.get("created_at") or now,
        }
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to block user.") from exc


def delete_block_record(
    blocker_id: Any,
    blocked_id: Any,
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Remove a block record created by blocker_id against blocked_id."""
    b_oid = _coerce_oid(blocker_id, "blocker_id")
    t_oid = _coerce_oid(blocked_id, "blocked_id")
    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    try:
        res = target_db[USER_BLOCKS_COLLECTION].delete_one({"blocker_id": b_oid, "blocked_id": t_oid})
        return bool(res.deleted_count)
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to unblock user.") from exc


def has_blocked(
    blocker_id: Any,
    blocked_id: Any,
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Return True if blocker_id has blocked blocked_id."""
    b_oid = _coerce_oid(blocker_id, "blocker_id")
    t_oid = _coerce_oid(blocked_id, "blocked_id")
    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    try:
        return (
            target_db[USER_BLOCKS_COLLECTION].count_documents(
                {"blocker_id": b_oid, "blocked_id": t_oid}, limit=1
            )
            > 0
        )
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to verify block state.") from exc


def is_blocked_between(
    user_a: Any,
    user_b: Any,
    *,
    db: Database[Any] | None = None,
) -> bool:
    """Return True if either user_a blocked user_b or user_b blocked user_a."""
    a_oid = _coerce_oid(user_a, "user_a")
    b_oid = _coerce_oid(user_b, "user_b")
    if a_oid == b_oid:
        return False
    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    try:
        return (
            target_db[USER_BLOCKS_COLLECTION].count_documents(
                {
                    "$or": [
                        {"blocker_id": a_oid, "blocked_id": b_oid},
                        {"blocker_id": b_oid, "blocked_id": a_oid},
                    ]
                },
                limit=1,
            )
            > 0
        )
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to verify block relationship.") from exc


def list_blocked_user_ids(
    user_id: Any,
    *,
    db: Database[Any] | None = None,
) -> set[ObjectId]:
    """Return all peer ObjectIds where user_id blocked peer OR peer blocked user_id."""
    uid = _coerce_oid(user_id, "user_id")
    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    try:
        docs = list(
            target_db[USER_BLOCKS_COLLECTION].find(
                {"$or": [{"blocker_id": uid}, {"blocked_id": uid}]},
                {"blocker_id": 1, "blocked_id": 1},
            )
        )
        blocked_ids: set[ObjectId] = set()
        for doc in docs:
            b = doc.get("blocker_id")
            t = doc.get("blocked_id")
            if b == uid and isinstance(t, ObjectId):
                blocked_ids.add(t)
            elif t == uid and isinstance(b, ObjectId):
                blocked_ids.add(b)
        return blocked_ids
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to load blocked users.") from exc


def list_blocks_by_user(
    blocker_id: Any,
    *,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """Return block records initiated by blocker_id, sorted newest first."""
    uid = _coerce_oid(blocker_id, "blocker_id")
    target_db = _resolve_db(db)
    ensure_block_indexes(target_db)
    try:
        docs = list(
            target_db[USER_BLOCKS_COLLECTION]
            .find({"blocker_id": uid})
            .sort([("created_at", DESCENDING)])
        )
        return [
            {
                "id": str(doc["_id"]),
                "blocker_id": str(doc["blocker_id"]),
                "blocked_id": str(doc["blocked_id"]),
                "reason": doc.get("reason") or "",
                "created_at": doc.get("created_at"),
            }
            for doc in docs
        ]
    except PyMongoError as exc:
        raise DatabaseConnectionError(message="Unable to list blocked users.") from exc
