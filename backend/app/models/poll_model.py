"""MongoDB poll and poll-vote models, indexes, and atomic voting (Stage 4)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_object_id

POLLS_COLLECTION = "polls"
POLL_VOTES_COLLECTION = "poll_votes"


def ensure_poll_indexes(db: Database[Any]) -> None:
    """Create indexes for polls and unique per-user poll votes."""

    def _create(target_db: Database[Any]) -> None:
        target_db[POLLS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("conversation_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_polls_conv_created",
                )
            ]
        )
        target_db[POLL_VOTES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("poll_id", ASCENDING), ("user_id", ASCENDING)],
                    unique=True,
                    name="uq_poll_votes_poll_user",
                )
            ]
        )

    ensure_indexes_once(db, "polls_and_votes", _create)


def serialize_poll(doc: dict[str, Any], *, my_vote_option_id: str | None = None) -> dict[str, Any]:
    closes_at = doc.get("closes_at")
    created_at = doc.get("created_at")
    now = utc_now()
    is_closed = False
    if isinstance(closes_at, datetime):
        closes_aware = closes_at if closes_at.tzinfo else closes_at.replace(tzinfo=now.tzinfo)
        is_closed = closes_aware <= now

    return {
        "id": str(doc["_id"]),
        "conversation_id": str(doc["conversation_id"]),
        "creator_id": str(doc["creator_id"]),
        "question": doc.get("question", ""),
        "options": [
            {
                "id": str(opt["id"]),
                "text": str(opt["text"]),
                "vote_count": max(0, int(opt.get("vote_count") or 0)),
            }
            for opt in (doc.get("options") or [])
        ],
        "allow_vote_change": bool(doc.get("allow_vote_change", False)),
        "total_votes": max(0, int(doc.get("total_votes") or 0)),
        "my_vote_option_id": my_vote_option_id,
        "is_closed": is_closed,
        "closes_at": closes_at.isoformat() if isinstance(closes_at, datetime) else closes_at,
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
    }


def create_poll_record(
    *,
    conversation_id: ObjectId,
    creator_id: ObjectId,
    question: str,
    options: list[str],
    allow_vote_change: bool = False,
    closes_at: datetime | None = None,
) -> dict[str, Any]:
    db = mongo.get_db()
    ensure_poll_indexes(db)

    clean_q = sanitize_plain_text(str(question or ""), collapse_whitespace=True)[:240]
    if len(clean_q) < 2:
        raise ValidationError(message="Poll question must be at least 2 characters.")

    if not isinstance(options, list):
        raise ValidationError(message="Poll options must be a list.")

    clean_opts: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for raw_opt in options:
        opt_text = sanitize_plain_text(str(raw_opt or ""), collapse_whitespace=True)[:80]
        if not opt_text:
            continue
        key = opt_text.lower()
        if key in seen_texts:
            continue
        seen_texts.add(key)
        clean_opts.append({"id": uuid4().hex[:12], "text": opt_text, "vote_count": 0})

    if len(clean_opts) < 2 or len(clean_opts) > 8:
        raise ValidationError(message="Poll must have between 2 and 8 unique options.")

    now = utc_now()
    if closes_at is not None:
        closes_aware = closes_at if closes_at.tzinfo else closes_at.replace(tzinfo=now.tzinfo)
        if closes_aware <= now:
            raise ValidationError(message="Poll closing time must be in the future.")

    doc: dict[str, Any] = {
        "conversation_id": conversation_id,
        "creator_id": creator_id,
        "question": clean_q,
        "options": clean_opts,
        "allow_vote_change": bool(allow_vote_change),
        "closes_at": closes_at,
        "total_votes": 0,
        "created_at": now,
        "updated_at": now,
    }
    res = db[POLLS_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


def cast_poll_vote_record(
    *,
    conversation_id: ObjectId,
    poll_id: ObjectId | str,
    user_id: ObjectId,
    option_id: str,
) -> dict[str, Any]:
    db = mongo.get_db()
    ensure_poll_indexes(db)
    p_oid = poll_id if isinstance(poll_id, ObjectId) else validate_object_id(poll_id, "poll_id")
    poll = db[POLLS_COLLECTION].find_one({"_id": p_oid, "conversation_id": conversation_id})
    if not poll:
        raise NotFoundError(message="Poll not found in this conversation.")

    now = utc_now()
    closes_at = poll.get("closes_at")
    if isinstance(closes_at, datetime):
        closes_aware = closes_at if closes_at.tzinfo else closes_at.replace(tzinfo=now.tzinfo)
        if closes_aware <= now:
            raise ValidationError(message="This poll has closed.")

    target_opt_id = str(option_id or "").strip()
    opt_ids = {str(o["id"]) for o in (poll.get("options") or [])}
    if target_opt_id not in opt_ids:
        raise ValidationError(message="Selected poll option is invalid.")

    existing = db[POLL_VOTES_COLLECTION].find_one({"poll_id": p_oid, "user_id": user_id})
    if existing is None:
        try:
            db[POLL_VOTES_COLLECTION].insert_one(
                {
                    "poll_id": p_oid,
                    "conversation_id": conversation_id,
                    "user_id": user_id,
                    "option_id": target_opt_id,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        except DuplicateKeyError as exc:
            raise ConflictError(message="You have already voted on this poll.") from exc

        updated = db[POLLS_COLLECTION].find_one_and_update(
            {"_id": p_oid, "options.id": target_opt_id},
            {"$inc": {"options.$.vote_count": 1, "total_votes": 1}, "$set": {"updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        return updated or poll

    if not poll.get("allow_vote_change", False):
        raise ConflictError(message="You have already voted on this poll.")

    old_opt_id = str(existing.get("option_id") or "")
    if old_opt_id == target_opt_id:
        return poll

    db[POLL_VOTES_COLLECTION].update_one(
        {"_id": existing["_id"]},
        {"$set": {"option_id": target_opt_id, "updated_at": now}},
    )
    old_idx = next((i for i, o in enumerate(poll.get("options") or []) if str(o["id"]) == old_opt_id), None)
    new_idx = next((i for i, o in enumerate(poll.get("options") or []) if str(o["id"]) == target_opt_id), None)
    inc_fields: dict[str, int] = {}
    if old_idx is not None and int(poll["options"][old_idx].get("vote_count") or 0) > 0:
        inc_fields[f"options.{old_idx}.vote_count"] = -1
    if new_idx is not None:
        inc_fields[f"options.{new_idx}.vote_count"] = 1
    updated = db[POLLS_COLLECTION].find_one_and_update(
        {"_id": p_oid},
        {"$inc": inc_fields, "$set": {"updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    return updated or poll
