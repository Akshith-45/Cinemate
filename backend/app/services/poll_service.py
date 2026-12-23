"""Poll creation, voting, and hydration service (Stage 4)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

from app.extensions import mongo
from app.models import (
    POLL_VOTES_COLLECTION,
    POLLS_COLLECTION,
    cast_poll_vote_record,
    create_message_record,
    create_poll_record,
    ensure_poll_indexes,
    require_conversation_member,
    serialize_message,
    serialize_poll,
)
from app.services.realtime_service import publish_chat_event
from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
from app.utils.errors import ValidationError
from app.utils.validators import validate_object_id


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    return value if isinstance(value, ObjectId) else validate_object_id(value, field_name)


def _parse_closes_at(raw_value: Any) -> datetime | None:
    if raw_value is None or raw_value == "":
        return None
    if isinstance(raw_value, datetime):
        return raw_value if raw_value.tzinfo else raw_value.replace(tzinfo=timezone.utc)
    if isinstance(raw_value, str):
        try:
            dt = datetime.fromisoformat(raw_value.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise ValidationError(message="Invalid poll closing timestamp.") from exc
    raise ValidationError(message="Invalid poll closing timestamp.")


def create_poll_in_conversation(
    conversation_id: ObjectId | str,
    creator_id: ObjectId | str,
    *,
    question: str,
    options: list[str],
    allow_vote_change: bool = False,
    closes_at: Any = None,
) -> dict[str, Any]:
    uid = _coerce_oid(creator_id, "creator_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    if conv_doc.get("conversation_type") == "direct":
        raise ValidationError(message="Polls are supported in group conversations and community channels.")

    parsed_close = _parse_closes_at(closes_at)
    poll_doc = create_poll_record(
        conversation_id=conv_doc["_id"],
        creator_id=uid,
        question=question,
        options=options,
        allow_vote_change=bool(allow_vote_change),
        closes_at=parsed_close,
    )
    msg_doc = create_message_record(
        conversation_id=conv_doc["_id"],
        context_type=conv_doc.get("conversation_type", "group"),
        sender_id=uid,
        content=poll_doc["question"],
        message_type="poll",
        poll_id=poll_doc["_id"],
    )
    authors = fetch_authors_by_ids([uid])
    sender_summary = build_safe_author_summary(authors.get(str(uid)))
    serialized_poll = serialize_poll(poll_doc)
    serialized_msg = serialize_message(msg_doc, sender_summary=sender_summary, poll=serialized_poll)

    publish_chat_event(
        conv_doc["_id"],
        "message.created",
        {"message": serialized_msg},
        actor_id=uid,
    )
    return {"poll": serialized_poll, "message": serialized_msg}


def vote_in_poll(
    conversation_id: ObjectId | str,
    poll_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    option_id: str,
) -> dict[str, Any]:
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    updated_poll = cast_poll_vote_record(
        conversation_id=conv_doc["_id"],
        poll_id=poll_id,
        user_id=uid,
        option_id=option_id,
    )
    serialized_poll = serialize_poll(updated_poll, my_vote_option_id=str(option_id))
    publish_chat_event(
        conv_doc["_id"],
        "poll.updated",
        {"poll": serialized_poll},
        actor_id=uid,
    )
    return {"poll": serialized_poll}


def hydrate_polls_for_messages(
    message_docs: list[dict[str, Any]],
    user_id: ObjectId,
) -> dict[ObjectId, dict[str, Any]]:
    poll_ids = [m["poll_id"] for m in message_docs if m.get("poll_id")]
    if not poll_ids:
        return {}
    db = mongo.get_db()
    ensure_poll_indexes(db)
    polls = list(db[POLLS_COLLECTION].find({"_id": {"$in": poll_ids}}))
    votes = list(db[POLL_VOTES_COLLECTION].find({"poll_id": {"$in": poll_ids}, "user_id": user_id}))
    vote_by_poll = {v["poll_id"]: str(v["option_id"]) for v in votes}
    return {
        p["_id"]: serialize_poll(p, my_vote_option_id=vote_by_poll.get(p["_id"]))
        for p in polls
    }
