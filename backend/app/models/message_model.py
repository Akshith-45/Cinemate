"""MongoDB unified message and realtime event models, indexes, and persistence."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database

from app.extensions import mongo
from app.models.conversation_model import CONVERSATIONS_COLLECTION
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_object_id

MESSAGES_COLLECTION = "messages"
CHAT_EVENTS_COLLECTION = "chat_realtime_events"

VALID_MESSAGE_TYPES: frozenset[str] = frozenset({"text", "attachment", "poll", "system"})
MAX_MESSAGE_CONTENT_LENGTH = 2000


def ensure_message_indexes(db: Database[Any]) -> None:
    """Create chronological pagination, sender, and TTL realtime event indexes."""

    def _create(target_db: Database[Any]) -> None:
        target_db[MESSAGES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("conversation_id", ASCENDING), ("created_at", DESCENDING), ("_id", DESCENDING)],
                    name="idx_messages_conv_created",
                ),
                IndexModel(
                    [("sender_id", ASCENDING), ("created_at", DESCENDING)],
                    name="idx_messages_sender_created",
                ),
            ]
        )
        target_db[CHAT_EVENTS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("conversation_id", ASCENDING), ("_id", ASCENDING)],
                    name="idx_chat_events_conv_id",
                ),
                IndexModel(
                    [("expires_at", ASCENDING)],
                    expireAfterSeconds=0,
                    name="ttl_chat_events_expires",
                ),
            ]
        )

    ensure_indexes_once(db, "messages_and_chat_events", _create)


def format_message_preview(
    *,
    content: str = "",
    attachments: list[dict[str, Any]] | None = None,
    message_type: str = "text",
    is_deleted: bool = False,
) -> str:
    """Return a clean semantic preview string for conversation sidebars."""
    if is_deleted:
        return "Message deleted"
    if message_type == "poll":
        return "Created a poll"

    clean_content = sanitize_plain_text(str(content or ""), collapse_whitespace=True)[:120]
    if clean_content:
        return clean_content

    atts = list(attachments or [])
    if atts:
        att_type = str(atts[0].get("type") or "").strip().lower()
        if att_type == "movie":
            return "Shared a movie"
        if att_type == "tv":
            return "Shared a TV show"
        if att_type == "gif":
            return "Sent a GIF"
        return "Sent an attachment"

    return ""


def serialize_message(
    doc: dict[str, Any],
    *,
    sender_summary: dict[str, Any] | None = None,
    poll: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Serialize a message document for API and realtime responses."""
    is_deleted = doc.get("deleted_at") is not None
    created_at = doc.get("created_at")
    updated_at = doc.get("updated_at")
    edited_at = doc.get("edited_at")
    deleted_at = doc.get("deleted_at")

    return {
        "id": str(doc["_id"]),
        "conversation_id": str(doc["conversation_id"]),
        "context_type": doc.get("context_type", "direct"),
        "sender_id": str(doc["sender_id"]),
        "sender": sender_summary,
        "is_bot": bool(doc.get("is_bot", False)),
        "bot_metadata": None if is_deleted else doc.get("bot_metadata"),
        "content": "" if is_deleted else str(doc.get("content") or ""),
        "message_type": doc.get("message_type", "text"),
        "attachments": [] if is_deleted else list(doc.get("attachments") or []),
        "reply_to_id": str(doc["reply_to_id"]) if doc.get("reply_to_id") else None,
        "poll_id": str(doc["poll_id"]) if doc.get("poll_id") else None,
        "poll": poll if not is_deleted else None,
        "reactions": {} if is_deleted else dict(doc.get("reactions") or {}),
        "is_edited": edited_at is not None and not is_deleted,
        "is_deleted": is_deleted,
        "edited_at": edited_at.isoformat() if isinstance(edited_at, datetime) else edited_at,
        "deleted_at": deleted_at.isoformat() if isinstance(deleted_at, datetime) else deleted_at,
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
        "updated_at": updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
    }


def create_message_record(
    *,
    conversation_id: ObjectId,
    context_type: str,
    sender_id: ObjectId,
    content: str,
    attachments: list[dict[str, Any]] | None = None,
    reply_to_id: ObjectId | None = None,
    message_type: str = "text",
    poll_id: ObjectId | None = None,
    is_bot: bool = False,
    bot_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist a message document and update its parent conversation's last_message."""
    db = mongo.get_db()
    ensure_message_indexes(db)

    clean_content = sanitize_plain_text(str(content or ""), allow_newlines=True)[:MAX_MESSAGE_CONTENT_LENGTH]
    clean_attachments = list(attachments or [])
    if not clean_content and not clean_attachments and not poll_id:
        raise ValidationError(
            message="Message must contain text or at least one attachment.",
            errors={"content": "Message cannot be empty."},
        )

    effective_type = message_type if message_type in VALID_MESSAGE_TYPES else "text"
    if not clean_content and clean_attachments and effective_type == "text":
        effective_type = "attachment"

    now = utc_now()
    doc: dict[str, Any] = {
        "conversation_id": conversation_id,
        "context_type": context_type,
        "sender_id": sender_id,
        "is_bot": bool(is_bot),
        "bot_metadata": bot_metadata,
        "content": clean_content,
        "message_type": effective_type,
        "attachments": clean_attachments,
        "reply_to_id": reply_to_id,
        "poll_id": poll_id,
        "reactions": {},
        "edited_at": None,
        "deleted_at": None,
        "created_at": now,
        "updated_at": now,
    }
    res = db[MESSAGES_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id

    preview = format_message_preview(
        content=clean_content,
        attachments=clean_attachments,
        message_type=effective_type,
    )

    db[CONVERSATIONS_COLLECTION].update_one(
        {"_id": conversation_id},
        {
            "$set": {
                "last_message": {
                    "message_id": doc["_id"],
                    "sender_id": sender_id,
                    "preview": preview,
                    "message_type": effective_type,
                    "created_at": now,
                },
                "last_message_at": now,
                "updated_at": now,
            }
        },
    )
    return doc


def get_message_by_id(conversation_id: ObjectId, message_id: ObjectId | str) -> dict[str, Any]:
    """Fetch a single message within a conversation or raise NotFoundError."""
    mid = message_id if isinstance(message_id, ObjectId) else validate_object_id(message_id, "message_id")
    db = mongo.get_db()
    ensure_message_indexes(db)
    doc = db[MESSAGES_COLLECTION].find_one({"_id": mid, "conversation_id": conversation_id})
    if not doc:
        raise NotFoundError(message="Message not found.")
    return doc


def list_messages_paginated(
    conversation_id: ObjectId,
    *,
    limit: int = 30,
    before_id: ObjectId | None = None,
) -> tuple[list[dict[str, Any]], bool, str | None]:
    """Return (chronological_docs, has_more, next_cursor) for a conversation."""
    db = mongo.get_db()
    ensure_message_indexes(db)

    query: dict[str, Any] = {"conversation_id": conversation_id}
    if before_id is not None:
        query["_id"] = {"$lt": before_id}

    rows = list(
        db[MESSAGES_COLLECTION]
        .find(query)
        .sort([("_id", DESCENDING)])
        .limit(limit + 1)
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    page_rows.reverse()  # Oldest -> newest for display
    next_cursor = str(page_rows[0]["_id"]) if has_more and page_rows else None
    return page_rows, has_more, next_cursor


def edit_message_record(
    conversation_id: ObjectId,
    message_id: ObjectId,
    *,
    content: str,
) -> dict[str, Any]:
    """Update message content and edited_at timestamp."""
    clean_content = sanitize_plain_text(str(content or ""), allow_newlines=True)[:MAX_MESSAGE_CONTENT_LENGTH]
    if not clean_content:
        raise ValidationError(message="Updated message content cannot be empty.")

    db = mongo.get_db()
    ensure_message_indexes(db)
    now = utc_now()
    updated = db[MESSAGES_COLLECTION].find_one_and_update(
        {"_id": message_id, "conversation_id": conversation_id, "deleted_at": None},
        {"$set": {"content": clean_content, "edited_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Message not found or already deleted.")
    db[CONVERSATIONS_COLLECTION].update_one(
        {"_id": conversation_id, "last_message.message_id": message_id},
        {"$set": {"last_message.preview": clean_content[:120], "updated_at": now}},
    )
    return updated


def soft_delete_message_record(
    conversation_id: ObjectId,
    message_id: ObjectId,
) -> dict[str, Any]:
    """Soft-delete a message while preserving thread structure."""
    db = mongo.get_db()
    ensure_message_indexes(db)
    now = utc_now()
    updated = db[MESSAGES_COLLECTION].find_one_and_update(
        {"_id": message_id, "conversation_id": conversation_id, "deleted_at": None},
        {
            "$set": {
                "content": "",
                "attachments": [],
                "reactions": {},
                "deleted_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Message not found or already deleted.")
    db[CONVERSATIONS_COLLECTION].update_one(
        {"_id": conversation_id, "last_message.message_id": message_id},
        {"$set": {"last_message.preview": "Message deleted", "updated_at": now}},
    )
    return updated


def toggle_message_reaction_record(
    conversation_id: ObjectId,
    message_id: ObjectId,
    user_id: ObjectId,
    *,
    emoji: str,
) -> tuple[dict[str, Any], bool]:
    """Toggle a user's emoji reaction on a non-deleted message."""
    clean_emoji = sanitize_plain_text(str(emoji or ""), collapse_whitespace=True)[:16]
    if not clean_emoji or "." in clean_emoji or "$" in clean_emoji:
        raise ValidationError(message="Invalid reaction emoji.")

    db = mongo.get_db()
    ensure_message_indexes(db)
    existing = db[MESSAGES_COLLECTION].find_one(
        {"_id": message_id, "conversation_id": conversation_id, "deleted_at": None}
    )
    if not existing:
        raise NotFoundError(message="Message not found or already deleted.")

    uid_str = str(user_id)
    reactions = dict(existing.get("reactions") or {})
    users_for_emoji = list(reactions.get(clean_emoji) or [])
    if uid_str in users_for_emoji:
        users_for_emoji = [u for u in users_for_emoji if u != uid_str]
        added = False
    else:
        if len(reactions) >= 20 and clean_emoji not in reactions:
            raise ValidationError(message="Maximum unique reactions reached on this message.")
        users_for_emoji.append(uid_str)
        added = True

    now = utc_now()
    update_op: dict[str, Any] = {"$set": {"updated_at": now}}
    if users_for_emoji:
        update_op["$set"][f"reactions.{clean_emoji}"] = users_for_emoji
    else:
        update_op["$unset"] = {f"reactions.{clean_emoji}": ""}

    updated = db[MESSAGES_COLLECTION].find_one_and_update(
        {"_id": message_id, "conversation_id": conversation_id, "deleted_at": None},
        update_op,
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Message not found or already deleted.")
    return updated, added


def insert_realtime_event(
    *,
    conversation_id: ObjectId,
    event_type: str,
    payload: dict[str, Any],
    actor_id: ObjectId | None = None,
    ttl_seconds: int = 3600,
) -> dict[str, Any]:
    """Persist a short-lived realtime event for cross-worker SSE delivery."""
    db = mongo.get_db()
    ensure_message_indexes(db)
    now = utc_now()
    doc: dict[str, Any] = {
        "conversation_id": conversation_id,
        "event_type": str(event_type),
        "actor_id": actor_id,
        "payload": payload,
        "created_at": now,
        "expires_at": now + timedelta(seconds=max(60, ttl_seconds)),
    }
    res = db[CHAT_EVENTS_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc
