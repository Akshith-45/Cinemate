"""Competitive multiplayer movie quiz room lifecycle, anti-cheat, and scoring service (Phase 5.3)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    DEFAULT_PRIVACY_SETTINGS,
    QUIZ_QUESTIONS_COLLECTION,
    QUIZ_ROOMS_COLLECTION,
    USER_COLLECTION,
    create_quiz_room_record,
    ensure_quiz_room_indexes,
    get_quiz_room_by_code,
    get_quiz_room_by_id,
)
from app.models.quiz_question_model import VALID_QUIZ_DIFFICULTIES
from app.models.user_model import utc_now
from app.services import notification_service, quiz_question_service
from app.utils.errors import AppError, AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.validators import (
    validate_media_type,
    validate_movie_snapshot,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

BASE_CORRECT_POINTS = 100
MAX_SPEED_BONUS = 20
LOBBY_EXPIRY_MINUTES = 30


def _coerce_oid(value: Any, field_name: str = "id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_participant(room: dict[str, Any], user_id_str: str) -> bool:
    return any(str(pid) == user_id_str for pid in (room.get("participant_ids") or []))


def _is_invited(room: dict[str, Any], user_id_str: str) -> bool:
    return any(str(iid) == user_id_str for iid in (room.get("invited_user_ids") or []))


def _can_access_room(room: dict[str, Any], user_id_str: str) -> bool:
    return str(room["host_id"]) == user_id_str or _is_participant(room, user_id_str) or _is_invited(room, user_id_str)


def _serialize_room(room: dict[str, Any], *, viewer_id_str: str, questions_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Serialize quiz room with strict anti-cheat filtering for active rounds."""
    status = room.get("status", "lobby")
    current_idx = int(room.get("current_round_index", 0))
    question_ids = list(room.get("question_ids") or [])
    round_ends_at = _as_utc(room.get("round_ends_at"))
    round_started_at = _as_utc(room.get("round_started_at"))

    participants = sorted(
        list(room.get("participants") or []),
        key=lambda p: (-int(p.get("score", 0)), -int(p.get("correct_count", 0)), str(p.get("user_id", ""))),
    )

    current_question_payload = None
    has_answered_current = False
    if status == "active" and 0 <= current_idx < len(question_ids):
        qid = question_ids[current_idx]
        qdoc = questions_map.get(qid)
        if qdoc:
            # Anti-cheat: NEVER expose correct_index or explanation while round is active!
            current_question_payload = {
                "round_index": current_idx,
                "question_id": qdoc["question_id"],
                "movie_title": qdoc.get("movie_title", ""),
                "category": qdoc.get("category", "plot_details"),
                "difficulty": qdoc.get("difficulty", "medium"),
                "question_text": qdoc["question_text"],
                "options": list(qdoc["options"]),
            }
        round_answers = (room.get("answers") or {}).get(str(current_idx)) or {}
        has_answered_current = viewer_id_str in round_answers

    # Full post-match review revealed ONLY when completed
    match_review = None
    if status == "completed":
        match_review = []
        answers_by_round = room.get("answers") or {}
        for idx, qid in enumerate(question_ids):
            qdoc = questions_map.get(qid)
            if not qdoc:
                continue
            r_ans = answers_by_round.get(str(idx)) or {}
            my_ans = r_ans.get(viewer_id_str)
            match_review.append(
                {
                    "round_index": idx,
                    "question_id": qdoc["question_id"],
                    "movie_title": qdoc.get("movie_title", ""),
                    "category": qdoc.get("category", "plot_details"),
                    "difficulty": qdoc.get("difficulty", "medium"),
                    "question_text": qdoc["question_text"],
                    "options": list(qdoc["options"]),
                    "correct_index": int(qdoc["correct_index"]),
                    "explanation": qdoc.get("explanation", ""),
                    "my_answer": my_ans,
                }
            )

    created_at = _as_utc(room.get("created_at"))
    completed_at = _as_utc(room.get("completed_at"))
    expires_at = _as_utc(room.get("expires_at"))
    return {
        "id": str(room["_id"]),
        "room_code": room.get("room_code", ""),
        "host_id": str(room["host_id"]),
        "is_host": str(room["host_id"]) == viewer_id_str,
        "selected_movies": list(room.get("selected_movies") or []),
        "question_count": int(room.get("question_count", len(question_ids))),
        "round_duration_seconds": int(room.get("round_duration_seconds", 25)),
        "difficulty": room.get("difficulty", "mixed"),
        "visibility": room.get("visibility", "private"),
        "status": status,
        "cancel_reason": room.get("cancel_reason"),
        "current_round_index": current_idx,
        "round_started_at": round_started_at.isoformat() if round_started_at else None,
        "round_ends_at": round_ends_at.isoformat() if round_ends_at else None,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "has_answered_current": has_answered_current,
        "current_question": current_question_payload,
        "participants": participants,
        "match_review": match_review,
        "created_at": created_at.isoformat() if created_at else None,
        "completed_at": completed_at.isoformat() if completed_at else None,
    }


def _load_questions_map(question_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not question_ids:
        return {}
    db = mongo.get_db()
    docs = db[QUIZ_QUESTIONS_COLLECTION].find({"question_id": {"$in": question_ids}})
    return {d["question_id"]: d for d in docs}


def _maybe_expire_lobby_room(room: dict[str, Any]) -> dict[str, Any]:
    """Cancel an abandoned lobby room once its expiration timestamp has passed."""
    if room.get("status") != "lobby":
        return room
    now = utc_now()
    expires_at = _as_utc(room.get("expires_at"))
    if expires_at is None:
        created_at = _as_utc(room.get("created_at"))
        if created_at is not None:
            expires_at = created_at + timedelta(minutes=LOBBY_EXPIRY_MINUTES)
    if expires_at is None or now < expires_at:
        return room

    db = mongo.get_db()
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {"_id": room["_id"], "status": "lobby"},
        {"$set": {"status": "cancelled", "cancel_reason": "expired", "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return updated or room


def _maybe_advance_expired_round(room: dict[str, Any]) -> dict[str, Any]:
    """Advance room automatically if active round's timer has expired."""
    if room.get("status") != "active":
        return room
    ends_at = _as_utc(room.get("round_ends_at"))
    now = utc_now()
    if ends_at is None or now < ends_at:
        return room

    current_idx = int(room.get("current_round_index", 0))
    total_q = len(room.get("question_ids") or [])
    db = mongo.get_db()

    if current_idx + 1 >= total_q:
        updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
            {"_id": room["_id"], "status": "active", "current_round_index": current_idx},
            {"$set": {"status": "completed", "completed_at": now, "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        return updated or room

    next_end = now + timedelta(seconds=int(room.get("round_duration_seconds", 25)))
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {"_id": room["_id"], "status": "active", "current_round_index": current_idx},
        {
            "$set": {
                "current_round_index": current_idx + 1,
                "round_started_at": now,
                "round_ends_at": next_end,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return updated or room


def create_room(host_user_id: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Create a private invite-only movie battle room with validated questions."""
    host_oid = _coerce_oid(host_user_id, "host_user_id")
    raw_movies = data.get("selected_movies")
    if not isinstance(raw_movies, list) or not (1 <= len(raw_movies) <= 5):
        raise ValidationError(
            message="Validation failed",
            errors={"selected_movies": "Select between 1 and 5 movies."},
        )

    cleaned_movies: list[dict[str, Any]] = []
    seen_movies: set[tuple[str, int]] = set()
    for idx, m in enumerate(raw_movies):
        if not isinstance(m, dict):
            raise ValidationError(
                message="Validation failed",
                errors={"selected_movies": f"selected_movies[{idx}] must be an object."},
            )
        tid = validate_tmdb_id(m.get("tmdb_id"), f"selected_movies[{idx}].tmdb_id")
        mtype = validate_media_type(m.get("media_type", "movie"), f"selected_movies[{idx}].media_type")
        if mtype != "movie":
            raise ValidationError(
                message="Validation failed",
                errors={"selected_movies": "Phase 5.3 supports movie battles only."},
            )
        if (mtype, tid) in seen_movies:
            continue
        seen_movies.add((mtype, tid))
        snap = validate_movie_snapshot(
            {k: m.get(k) for k in ("title", "release_year", "poster_path") if m.get(k) is not None}
        )
        cleaned_movies.append(
            {
                "tmdb_id": tid,
                "media_type": mtype,
                "title": snap.get("title") or f"Movie #{tid}",
                "release_year": snap.get("release_year"),
                "poster_path": snap.get("poster_path"),
            }
        )

    question_count = int(
        validate_number_range(
            data.get("question_count", 5),
            field_name="question_count",
            min_val=3,
            max_val=15,
            integer_only=True,
        )
    )
    round_duration = int(
        validate_number_range(
            data.get("round_duration_seconds", 25),
            field_name="round_duration_seconds",
            min_val=10,
            max_val=60,
            integer_only=True,
        )
    )
    difficulty = str(data.get("difficulty") or "mixed").strip().lower()
    if difficulty != "mixed" and difficulty not in VALID_QUIZ_DIFFICULTIES:
        raise ValidationError(
            message="Validation failed",
            errors={"difficulty": "difficulty must be 'medium', 'hard', 'expert', or 'mixed'."},
        )

    invited_raw = data.get("invited_user_ids") or []
    if not isinstance(invited_raw, list) or len(invited_raw) > 20:
        raise ValidationError(
            message="Validation failed",
            errors={"invited_user_ids": "invited_user_ids must be a list of up to 20 user IDs."},
        )
    invited_oids: list[ObjectId] = []
    for raw_uid in invited_raw:
        oid = _coerce_oid(raw_uid, "invited_user_ids")
        if oid != host_oid and oid not in invited_oids:
            invited_oids.append(oid)

    db = mongo.get_db()
    host_doc = db[USER_COLLECTION].find_one({"_id": host_oid})
    if not host_doc:
        raise NotFoundError(message="Host user not found.", code="USER_NOT_FOUND")

    # Filter invited users to active non-private accounts
    valid_invited_oids: list[ObjectId] = []
    if invited_oids:
        for udoc in db[USER_COLLECTION].find({"_id": {"$in": invited_oids}, "account_status": "active"}):
            priv = {**DEFAULT_PRIVACY_SETTINGS, **(udoc.get("privacy_settings") or {})}
            if priv.get("profile_visibility", "public") != "private":
                valid_invited_oids.append(udoc["_id"])

    questions = quiz_question_service.ensure_questions_for_movies(
        cleaned_movies,
        target_count=question_count,
        difficulty=difficulty,
    )
    if len(questions) < question_count:
        raise ValidationError(
            message="Insufficient approved questions exist for the selected movies.",
            errors={"question_count": f"Only {len(questions)} approved questions available."},
        )

    q_ids = [q["question_id"] for q in questions[:question_count]]
    q_map = {q["question_id"]: q for q in questions[:question_count]}
    room = create_quiz_room_record(
        host_doc=host_doc,
        selected_movies=cleaned_movies,
        question_ids=q_ids,
        question_count=question_count,
        round_duration_seconds=round_duration,
        difficulty=difficulty,
        invited_user_oids=valid_invited_oids,
    )

    host_label = f"@{host_doc['username']}" if host_doc.get("username") else (host_doc.get("display_name") or "A friend")
    for inv_oid in valid_invited_oids:
        notification_service.create_notification(
            recipient_id=inv_oid,
            sender_id=host_oid,
            notification_type="quiz_invite",
            related_resource_id=str(room["_id"]),
            related_resource_type="quiz_room",
            message=f"{host_label} invited you to a Movie Battle ({cleaned_movies[0]['title']})!",
            metadata={"room_code": room["room_code"]},
        )

    return _serialize_room(room, viewer_id_str=str(host_oid), questions_map=q_map)


def get_room(user_id: Any, room_id: Any) -> dict[str, Any]:
    """Retrieve quiz room state (access-controlled & anti-cheat filtered)."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = get_quiz_room_by_id(room_id)
    if not _can_access_room(room, uid_str):
        raise AuthorizationError(
            message="You do not have access to this private quiz room.",
            code="FORBIDDEN_QUIZ_ROOM",
        )
    room = _maybe_expire_lobby_room(room)
    room = _maybe_advance_expired_round(room)
    q_map = _load_questions_map(list(room.get("question_ids") or []))
    return _serialize_room(room, viewer_id_str=uid_str, questions_map=q_map)


def join_room(user_id: Any, *, room_id: Any = None, room_code: str | None = None) -> dict[str, Any]:
    """Join a quiz room via invite (room_id) or room_code."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    if room_id is not None:
        room = get_quiz_room_by_id(room_id)
        if not _can_access_room(room, uid_str):
            raise AuthorizationError(
                message="You must be invited to join this private room.",
                code="FORBIDDEN_QUIZ_ROOM",
            )
    elif room_code:
        room = get_quiz_room_by_code(room_code)
        if room.get("invited_user_ids") and not _can_access_room(room, uid_str):
            raise AuthorizationError(
                message="You must be invited to join this private room.",
                code="FORBIDDEN_QUIZ_ROOM",
            )
    else:
        raise ValidationError(message="Validation failed", errors={"room_code": "room_code is required."})

    room = _maybe_expire_lobby_room(room)
    q_map = _load_questions_map(list(room.get("question_ids") or []))
    if _is_participant(room, uid_str):
        return _serialize_room(room, viewer_id_str=uid_str, questions_map=q_map)

    if room.get("status") != "lobby":
        raise ValidationError(
            message="This battle has already started or ended.",
            errors={"status": "Cannot join a battle after it has started."},
        )

    db = mongo.get_db()
    user_doc = db[USER_COLLECTION].find_one({"_id": uid})
    if not user_doc:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    now = utc_now()
    participant_entry = {
        "user_id": uid_str,
        "username": user_doc.get("username"),
        "display_name": user_doc.get("display_name", ""),
        "profile_picture_url": user_doc.get("profile_picture_url", ""),
        "joined_at": now.isoformat(),
        "score": 0,
        "correct_count": 0,
        "streak": 0,
        "best_streak": 0,
    }
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {"_id": room["_id"], "status": "lobby", "participant_ids": {"$ne": uid}},
        {
            "$push": {"participant_ids": uid, "participants": participant_entry},
            "$set": {"updated_at": now},
        },
        return_document=ReturnDocument.AFTER,
    )
    return _serialize_room(updated or room, viewer_id_str=uid_str, questions_map=q_map)


def start_room(user_id: Any, room_id: Any) -> dict[str, Any]:
    """Start the quiz battle (host only)."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = _maybe_expire_lobby_room(get_quiz_room_by_id(room_id))
    if str(room["host_id"]) != uid_str:
        raise AuthorizationError(
            message="Only the room host can start the battle.",
            code="FORBIDDEN_QUIZ_HOST",
        )
    if room.get("status") != "lobby":
        raise ValidationError(message="Battle has already started.", errors={"status": "Room is not in lobby."})

    now = utc_now()
    ends_at = now + timedelta(seconds=int(room.get("round_duration_seconds", 25)))
    db = mongo.get_db()
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {"_id": room["_id"], "status": "lobby"},
        {
            "$set": {
                "status": "active",
                "current_round_index": 0,
                "round_started_at": now,
                "round_ends_at": ends_at,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    final_room = updated or room
    q_map = _load_questions_map(list(final_room.get("question_ids") or []))
    return _serialize_room(final_room, viewer_id_str=uid_str, questions_map=q_map)


def submit_answer(
    user_id: Any,
    room_id: Any,
    *,
    round_index: Any,
    selected_index: Any,
) -> dict[str, Any]:
    """Validate and score a participant's round answer authoritatively on the server."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = get_quiz_room_by_id(room_id)
    if not _is_participant(room, uid_str):
        raise AuthorizationError(
            message="Only room participants can submit answers.",
            code="FORBIDDEN_QUIZ_PARTICIPANT",
        )
    if room.get("status") != "active":
        raise ValidationError(message="This battle is not currently active.", errors={"status": "Battle not active."})

    if not isinstance(round_index, int) or isinstance(round_index, bool):
        raise ValidationError(message="Validation failed", errors={"round_index": "round_index must be an integer."})
    if not isinstance(selected_index, int) or isinstance(selected_index, bool) or selected_index not in {0, 1, 2, 3}:
        raise ValidationError(message="Validation failed", errors={"selected_index": "selected_index must be 0, 1, 2, or 3."})

    current_idx = int(room.get("current_round_index", 0))
    if round_index != current_idx:
        raise ValidationError(
            message="Answer submitted for wrong round.",
            errors={"round_index": f"Current active round is {current_idx}."},
        )

    now = utc_now()
    ends_at = _as_utc(room.get("round_ends_at"))
    started_at = _as_utc(room.get("round_started_at")) or now
    if ends_at and now > ends_at:
        raise ValidationError(
            message="Time expired for this round.",
            errors={"round_index": "Round timer has expired."},
        )

    answers = dict(room.get("answers") or {})
    round_key = str(current_idx)
    round_answers = dict(answers.get(round_key) or {})
    if uid_str in round_answers:
        raise ConflictError(
            message="You have already answered this round.",
            code="DUPLICATE_QUIZ_ANSWER",
        )

    question_ids = list(room.get("question_ids") or [])
    q_map = _load_questions_map(question_ids)
    qdoc = q_map.get(question_ids[current_idx])
    if not qdoc:
        raise NotFoundError(message="Question not found.", code="QUIZ_QUESTION_NOT_FOUND")

    is_correct = int(selected_index) == int(qdoc["correct_index"])
    duration_sec = max(1, int(room.get("round_duration_seconds", 25)))
    elapsed_sec = max(0.0, (now - started_at).total_seconds())
    remaining_ratio = max(0.0, min(1.0, (duration_sec - elapsed_sec) / duration_sec))
    response_time_ms = int(round(elapsed_sec * 1000))

    participants = list(room.get("participants") or [])
    participant_entry = next((p for p in participants if p.get("user_id") == uid_str), None)
    if participant_entry is None:
        raise AuthorizationError(
            message="Only room participants can submit answers.",
            code="FORBIDDEN_QUIZ_PARTICIPANT",
        )

    points_earned = 0
    if is_correct:
        new_streak = int(participant_entry.get("streak", 0)) + 1
        speed_bonus = int(round(MAX_SPEED_BONUS * remaining_ratio))
        points_earned = BASE_CORRECT_POINTS + speed_bonus
        new_best_streak = max(int(participant_entry.get("best_streak", 0)), new_streak)
    else:
        new_streak = 0
        new_best_streak = int(participant_entry.get("best_streak", 0))

    answer_record = {
        "selected_index": int(selected_index),
        "is_correct": is_correct,
        "points_earned": points_earned,
        "response_time_ms": response_time_ms,
        "answered_at": now.isoformat(),
    }

    db = mongo.get_db()
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {
            "_id": room["_id"],
            "status": "active",
            "current_round_index": current_idx,
            "participants.user_id": uid_str,
            f"answers.{round_key}.{uid_str}": {"$exists": False},
        },
        {
            "$set": {
                f"answers.{round_key}.{uid_str}": answer_record,
                "participants.$.streak": new_streak,
                "participants.$.best_streak": new_best_streak,
                "updated_at": now,
            },
            "$inc": {
                "participants.$.score": points_earned,
                "participants.$.correct_count": 1 if is_correct else 0,
            },
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise ConflictError(
            message="You have already answered this round or the round already advanced.",
            code="DUPLICATE_QUIZ_ANSWER",
        )

    # Atomically auto-advance if all participants have now answered this round
    updated_round_answers = (updated.get("answers") or {}).get(round_key) or {}
    if len(updated_round_answers) >= len(updated.get("participants") or []):
        if current_idx + 1 >= len(question_ids):
            advance_set = {"status": "completed", "completed_at": now, "updated_at": now}
        else:
            advance_set = {
                "current_round_index": current_idx + 1,
                "round_started_at": now,
                "round_ends_at": now + timedelta(seconds=duration_sec),
                "updated_at": now,
            }
        advanced = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
            {"_id": room["_id"], "status": "active", "current_round_index": current_idx},
            {"$set": advance_set},
            return_document=ReturnDocument.AFTER,
        )
        if advanced is not None:
            updated = advanced

    return _serialize_room(updated, viewer_id_str=uid_str, questions_map=q_map)


def advance_round(user_id: Any, room_id: Any) -> dict[str, Any]:
    """Host (or any participant after timer expiry) advances to next round or completes."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = get_quiz_room_by_id(room_id)
    if not _is_participant(room, uid_str):
        raise AuthorizationError(message="Forbidden.", code="FORBIDDEN_QUIZ_PARTICIPANT")
    if room.get("status") in ("completed", "cancelled"):
        raise ValidationError(
            message="Cannot advance a completed or cancelled match.",
            errors={"status": "Match is already finished."},
        )
    if room.get("status") != "active":
        q_map = _load_questions_map(list(room.get("question_ids") or []))
        return _serialize_room(room, viewer_id_str=uid_str, questions_map=q_map)

    now = utc_now()
    ends_at = _as_utc(room.get("round_ends_at"))
    if str(room["host_id"]) != uid_str and (ends_at is None or now < ends_at):
        raise AuthorizationError(
            message="Only the host can force-advance before the round timer expires.",
            code="FORBIDDEN_QUIZ_HOST",
        )

    current_idx = int(room.get("current_round_index", 0))
    question_ids = list(room.get("question_ids") or [])
    db = mongo.get_db()
    if current_idx + 1 >= len(question_ids):
        updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
            {"_id": room["_id"], "status": "active", "current_round_index": current_idx},
            {"$set": {"status": "completed", "completed_at": now, "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
    else:
        next_end = now + timedelta(seconds=int(room.get("round_duration_seconds", 25)))
        updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
            {"_id": room["_id"], "status": "active", "current_round_index": current_idx},
            {
                "$set": {
                    "current_round_index": current_idx + 1,
                    "round_started_at": now,
                    "round_ends_at": next_end,
                    "updated_at": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
    final_room = updated or room
    q_map = _load_questions_map(question_ids)
    return _serialize_room(final_room, viewer_id_str=uid_str, questions_map=q_map)


def list_user_rooms(user_id: Any, *, page: Any = 1, limit: Any = 20) -> dict[str, Any]:
    """List quiz rooms where user_id is host, participant, or invited."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    clean_page = validate_pagination_page(page, max_page=1000)
    raw_limit = int(limit.strip()) if isinstance(limit, str) and limit.strip().isdigit() else limit
    clean_limit = int(validate_number_range(raw_limit, "limit", min_val=1, max_val=40, integer_only=True))

    try:
        db = mongo.get_db()
        ensure_quiz_room_indexes(db)
        query = {"$or": [{"participant_ids": uid}, {"invited_user_ids": uid}]}
        total = db[QUIZ_ROOMS_COLLECTION].count_documents(query)
        skip = (clean_page - 1) * clean_limit
        rooms = list(
            db[QUIZ_ROOMS_COLLECTION]
            .find(query)
            .sort([("updated_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        items = [
            _serialize_room(_maybe_expire_lobby_room(r), viewer_id_str=uid_str, questions_map={})
            for r in rooms
        ]
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "has_next": clean_page * clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to list quiz rooms", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load quiz rooms.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def cancel_room(user_id: Any, room_id: Any) -> dict[str, Any]:
    """Cancel a lobby or active quiz room (host only)."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = get_quiz_room_by_id(room_id)
    if str(room["host_id"]) != uid_str:
        raise AuthorizationError(
            message="Only the room host can cancel the battle.",
            code="FORBIDDEN_QUIZ_HOST",
        )
    if room.get("status") == "completed":
        raise ValidationError(
            message="Completed matches cannot be modified.",
            errors={"status": "Match is already completed."},
        )
    if room.get("status") == "cancelled":
        return _serialize_room(room, viewer_id_str=uid_str, questions_map={})

    now = utc_now()
    db = mongo.get_db()
    updated = db[QUIZ_ROOMS_COLLECTION].find_one_and_update(
        {"_id": room["_id"], "status": {"$in": ["lobby", "active"]}},
        {"$set": {"status": "cancelled", "cancel_reason": "host_cancelled", "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return _serialize_room(updated or room, viewer_id_str=uid_str, questions_map={})


def rematch_room(user_id: Any, room_id: Any) -> dict[str, Any]:
    """Create a brand-new isolated rematch room from a completed or cancelled room."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    room = get_quiz_room_by_id(room_id)
    if not _is_participant(room, uid_str):
        raise AuthorizationError(
            message="Only match participants can start a rematch.",
            code="FORBIDDEN_QUIZ_PARTICIPANT",
        )
    if room.get("status") not in ("completed", "cancelled"):
        raise ValidationError(
            message="Finish or cancel the current match before starting a rematch.",
            errors={"status": "Match is still in progress."},
        )

    other_ids = [
        str(p.get("user_id"))
        for p in (room.get("participants") or [])
        if p.get("user_id") and str(p.get("user_id")) != uid_str
    ]
    return create_room(
        uid,
        {
            "selected_movies": list(room.get("selected_movies") or []),
            "question_count": int(room.get("question_count", 5)),
            "round_duration_seconds": int(room.get("round_duration_seconds", 25)),
            "difficulty": room.get("difficulty", "mixed"),
            "invited_user_ids": other_ids,
        },
    )


def _compute_user_match_stats(room: dict[str, Any], uid_str: str) -> dict[str, Any]:
    """Compute server-authoritative match summary, accuracy, and response time for uid_str."""
    participants = list(room.get("participants") or [])
    me = next((p for p in participants if p.get("user_id") == uid_str), None)
    my_score = int((me or {}).get("score", 0))
    my_correct = int((me or {}).get("correct_count", 0))
    q_count = max(1, int(room.get("question_count", len(room.get("question_ids") or []))))

    response_times: list[int] = []
    for round_map in (room.get("answers") or {}).values():
        if isinstance(round_map, dict) and uid_str in round_map:
            rt = round_map[uid_str].get("response_time_ms")
            if isinstance(rt, (int, float)) and rt >= 0:
                response_times.append(int(rt))
    avg_rt = int(round(sum(response_times) / len(response_times))) if response_times else None

    opponents = [
        {
            "user_id": p.get("user_id"),
            "username": p.get("username"),
            "display_name": p.get("display_name", ""),
            "score": int(p.get("score", 0)),
            "correct_count": int(p.get("correct_count", 0)),
        }
        for p in participants
        if p.get("user_id") != uid_str
    ]

    if not opponents:
        result = "solo"
    else:
        top_opp = max(o["score"] for o in opponents)
        if my_score > top_opp:
            result = "won"
        elif my_score < top_opp:
            result = "lost"
        else:
            result = "tie"

    completed_at = _as_utc(room.get("completed_at"))
    return {
        "room_id": str(room["_id"]),
        "room_code": room.get("room_code", ""),
        "selected_movies": list(room.get("selected_movies") or []),
        "question_count": q_count,
        "my_score": my_score,
        "my_correct_count": my_correct,
        "accuracy_pct": round((my_correct / q_count) * 100, 1),
        "avg_response_time_ms": avg_rt,
        "opponents": opponents,
        "result": result,
        "completed_at": completed_at.isoformat() if completed_at else None,
    }


def get_match_history(user_id: Any, *, page: Any = 1, limit: Any = 20) -> dict[str, Any]:
    """Return completed match history and aggregate statistics for user_id."""
    uid = _coerce_oid(user_id, "user_id")
    uid_str = str(uid)
    clean_page = validate_pagination_page(page, max_page=1000)
    raw_limit = int(limit.strip()) if isinstance(limit, str) and limit.strip().isdigit() else limit
    clean_limit = int(validate_number_range(raw_limit, "limit", min_val=1, max_val=40, integer_only=True))

    db = mongo.get_db()
    ensure_quiz_room_indexes(db)
    query = {"participant_ids": uid, "status": "completed"}
    total = db[QUIZ_ROOMS_COLLECTION].count_documents(query)
    skip = (clean_page - 1) * clean_limit
    rooms = list(
        db[QUIZ_ROOMS_COLLECTION]
        .find(query)
        .sort([("completed_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(clean_limit)
    )
    items = [_compute_user_match_stats(r, uid_str) for r in rooms]

    all_completed = list(db[QUIZ_ROOMS_COLLECTION].find(query).limit(200))
    wins = losses = ties = total_correct = total_questions = 0
    rt_samples: list[int] = []
    for r in all_completed:
        st = _compute_user_match_stats(r, uid_str)
        if st["result"] == "won":
            wins += 1
        elif st["result"] == "lost":
            losses += 1
        elif st["result"] == "tie":
            ties += 1
        total_correct += st["my_correct_count"]
        total_questions += st["question_count"]
        if st["avg_response_time_ms"] is not None:
            rt_samples.append(st["avg_response_time_ms"])

    return {
        "items": items,
        "summary": {
            "matches_played": total,
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "accuracy_pct": round((total_correct / total_questions) * 100, 1) if total_questions > 0 else 0.0,
            "avg_response_time_ms": int(round(sum(rt_samples) / len(rt_samples))) if rt_samples else None,
        },
        "page": clean_page,
        "limit": clean_limit,
        "total": total,
        "has_next": clean_page * clean_limit < total,
    }


def get_quiz_leaderboard(*, limit: Any = 20) -> dict[str, Any]:
    """Return competitive multiplayer quiz leaderboard aggregated from completed matches."""
    raw_limit = int(limit.strip()) if isinstance(limit, str) and limit.strip().isdigit() else limit
    clean_limit = int(validate_number_range(raw_limit, "limit", min_val=1, max_val=50, integer_only=True))

    db = mongo.get_db()
    ensure_quiz_room_indexes(db)
    # Only completed multiplayer rooms (>= 2 participants) count toward competitive leaderboard
    rooms = list(
        db[QUIZ_ROOMS_COLLECTION]
        .find({"status": "completed", "participants.1": {"$exists": True}})
        .sort([("completed_at", DESCENDING)])
        .limit(500)
    )

    stats_by_user: dict[str, dict[str, Any]] = {}
    for room in rooms:
        participants = list(room.get("participants") or [])
        if len(participants) < 2:
            continue
        top_score = max(int(p.get("score", 0)) for p in participants)
        winners = [p for p in participants if int(p.get("score", 0)) == top_score]
        q_count = max(1, int(room.get("question_count", len(room.get("question_ids") or []))))
        for p in participants:
            pid = str(p.get("user_id") or "")
            if not pid:
                continue
            entry = stats_by_user.setdefault(
                pid,
                {
                    "user_id": pid,
                    "username": p.get("username"),
                    "display_name": p.get("display_name", ""),
                    "matches_played": 0,
                    "wins": 0,
                    "total_score": 0,
                    "correct_count": 0,
                    "question_count": 0,
                },
            )
            entry["matches_played"] += 1
            entry["total_score"] += int(p.get("score", 0))
            entry["correct_count"] += int(p.get("correct_count", 0))
            entry["question_count"] += q_count
            if len(winners) == 1 and int(p.get("score", 0)) == top_score:
                entry["wins"] += 1

    ranked = sorted(
        stats_by_user.values(),
        key=lambda e: (-e["wins"], -e["total_score"], -e["correct_count"], e["user_id"]),
    )[:clean_limit]
    for idx, item in enumerate(ranked, start=1):
        item["rank"] = idx
        q_tot = max(1, item.pop("question_count"))
        item["accuracy_pct"] = round((item["correct_count"] / q_tot) * 100, 1)

    return {"items": ranked}
