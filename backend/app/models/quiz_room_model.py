"""MongoDB quiz_rooms collection model, indexes, and state helpers (Phase 5.3)."""

from __future__ import annotations

import logging
import secrets
import string
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, ConflictError, NotFoundError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

QUIZ_ROOMS_COLLECTION = "quiz_rooms"
VALID_ROOM_STATUSES: frozenset[str] = frozenset({"lobby", "active", "completed", "cancelled"})
_CODE_ALPHABET = string.ascii_uppercase + string.digits


def ensure_quiz_room_indexes(db: Database[Any]) -> None:
    """Create indexes on quiz_rooms idempotently."""
    db[QUIZ_ROOMS_COLLECTION].create_indexes(
        [
            IndexModel([("room_code", ASCENDING)], unique=True, name="uq_quiz_room_code"),
            IndexModel([("host_id", ASCENDING), ("created_at", DESCENDING)], name="idx_quiz_rooms_host_created"),
            IndexModel(
                [("invited_user_ids", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_quiz_rooms_invited_status",
            ),
            IndexModel(
                [("participant_ids", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_quiz_rooms_participant_status",
            ),
            IndexModel(
                [("participant_ids", ASCENDING), ("status", ASCENDING), ("completed_at", DESCENDING)],
                name="idx_quiz_rooms_participant_completed",
            ),
        ]
    )


def _generate_room_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))


def _coerce_oid(value: Any, field_name: str = "id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def create_quiz_room_record(
    *,
    host_doc: dict[str, Any],
    selected_movies: list[dict[str, Any]],
    question_ids: list[str],
    question_count: int,
    round_duration_seconds: int,
    difficulty: str,
    invited_user_oids: list[ObjectId],
) -> dict[str, Any]:
    """Insert a new quiz room in lobby state."""
    host_oid = host_doc["_id"]
    now = utc_now()
    host_participant = {
        "user_id": str(host_oid),
        "username": host_doc.get("username"),
        "display_name": host_doc.get("display_name", ""),
        "profile_picture_url": host_doc.get("profile_picture_url", ""),
        "joined_at": now.isoformat(),
        "score": 0,
        "correct_count": 0,
        "streak": 0,
        "best_streak": 0,
    }

    try:
        db = mongo.get_db()
        ensure_quiz_room_indexes(db)
        for _ in range(5):
            room_code = _generate_room_code()
            doc = {
                "room_code": room_code,
                "host_id": host_oid,
                "selected_movies": selected_movies,
                "question_ids": question_ids,
                "question_count": int(question_count),
                "round_duration_seconds": int(round_duration_seconds),
                "difficulty": difficulty,
                "visibility": "private",
                "invited_user_ids": invited_user_oids,
                "participant_ids": [host_oid],
                "participants": [host_participant],
                "status": "lobby",
                "current_round_index": 0,
                "round_started_at": None,
                "round_ends_at": None,
                "answers": {},
                "expires_at": now + timedelta(minutes=30),
                "cancel_reason": None,
                "created_at": now,
                "updated_at": now,
                "completed_at": None,
            }
            try:
                res = db[QUIZ_ROOMS_COLLECTION].insert_one(doc)
                doc["_id"] = res.inserted_id
                return doc
            except DuplicateKeyError:
                continue
        raise ConflictError(message="Unable to allocate unique room code.", code="ROOM_CODE_CONFLICT")
    except ConflictError:
        raise
    except PyMongoError as exc:
        logger.warning("Failed to create quiz room", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to create quiz room.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def get_quiz_room_by_id(room_id: Any) -> dict[str, Any]:
    """Fetch a quiz room by ObjectId or raise NotFoundError."""
    rid = _coerce_oid(room_id, "room_id")
    db = mongo.get_db()
    doc = db[QUIZ_ROOMS_COLLECTION].find_one({"_id": rid})
    if not doc:
        raise NotFoundError(message="Quiz room not found.", code="QUIZ_ROOM_NOT_FOUND")
    return doc


def get_quiz_room_by_code(room_code: str) -> dict[str, Any]:
    """Fetch a quiz room by 6-character room_code."""
    cleaned = str(room_code or "").strip().upper()
    db = mongo.get_db()
    doc = db[QUIZ_ROOMS_COLLECTION].find_one({"room_code": cleaned})
    if not doc:
        raise NotFoundError(message="Quiz room not found for that code.", code="QUIZ_ROOM_NOT_FOUND")
    return doc
