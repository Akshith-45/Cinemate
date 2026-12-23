"""MongoDB notifications collection model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_object_id

logger = logging.getLogger(__name__)

NOTIFICATIONS_COLLECTION = "notifications"
VALID_NOTIFICATION_TYPES: frozenset[str] = frozenset(
    {
        "new_follower",
        "follow_request",
        "follow_request_accepted",
        "review_liked",
        "review_commented",
        "comment_replied",
        "comment_liked",
        "achievement_unlocked",
        "challenge_completed",
        "quiz_invite",
        "direct_message",
        "group_message",
        "message_request",
        "message_request_accepted",
        "community_invite",
        "community_request",
        "community_request_approved",
        "community_request_rejected",
    }
)
VALID_RESOURCE_TYPES: frozenset[str] = frozenset(
    {"user", "review", "comment", "movie", "tv", "achievement", "challenge", "quiz_room", "conversation", "community"}
)


def ensure_notification_indexes(db: Database[Any]) -> None:
    """Create recipient, unread, chronological, and deduplication indexes."""
    db[NOTIFICATIONS_COLLECTION].create_indexes(
        [
            IndexModel(
                [("recipient_id", ASCENDING), ("created_at", DESCENDING)],
                name="idx_notifications_recipient_created",
            ),
            IndexModel(
                [("recipient_id", ASCENDING), ("is_read", ASCENDING), ("created_at", DESCENDING)],
                name="idx_notifications_recipient_unread",
            ),
            IndexModel(
                [
                    ("recipient_id", ASCENDING),
                    ("sender_id", ASCENDING),
                    ("notification_type", ASCENDING),
                    ("related_resource_id", ASCENDING),
                    ("related_resource_type", ASCENDING),
                ],
                unique=True,
                name="uq_notifications_dedup",
            ),
        ]
    )


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def serialize_notification(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize a MongoDB notification document safely."""
    created_at = doc.get("created_at")
    return {
        "id": str(doc["_id"]),
        "recipient_id": str(doc["recipient_id"]),
        "sender_id": str(doc["sender_id"]),
        "notification_type": doc.get("notification_type", ""),
        "related_resource_id": doc.get("related_resource_id", ""),
        "related_resource_type": doc.get("related_resource_type", ""),
        "message": doc.get("message", ""),
        "metadata": dict(doc.get("metadata") or {}),
        "is_read": bool(doc.get("is_read", False)),
        "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else created_at,
    }


def insert_notification_record(
    *,
    recipient_id: ObjectId | str,
    sender_id: ObjectId | str,
    notification_type: str,
    related_resource_id: str,
    related_resource_type: str,
    message: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Persist a notification idempotently; returns None on self-action or duplicate."""
    rec_oid = _coerce_oid(recipient_id, "recipient_id")
    snd_oid = _coerce_oid(sender_id, "sender_id")
    if rec_oid == snd_oid and notification_type not in {"achievement_unlocked", "challenge_completed"}:
        return None
    if notification_type not in VALID_NOTIFICATION_TYPES:
        raise ValidationError(
            message="Validation failed",
            errors={"notification_type": "Unsupported notification type."},
        )
    if related_resource_type not in VALID_RESOURCE_TYPES:
        raise ValidationError(
            message="Validation failed",
            errors={"related_resource_type": "Unsupported resource type."},
        )

    clean_message = sanitize_plain_text(message).strip()[:280]
    doc = {
        "recipient_id": rec_oid,
        "sender_id": snd_oid,
        "notification_type": notification_type,
        "related_resource_id": str(related_resource_id),
        "related_resource_type": related_resource_type,
        "message": clean_message,
        "metadata": dict(metadata or {}),
        "is_read": False,
        "created_at": utc_now(),
    }

    try:
        db = mongo.get_db()
        ensure_notification_indexes(db)
        res = db[NOTIFICATIONS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError:
        return None
    except PyMongoError as exc:
        logger.warning("Failed to insert notification", extra={"error_type": type(exc).__name__})
        return None


def mark_notification_read_record(notification_id: ObjectId | str, recipient_id: ObjectId | str) -> dict[str, Any]:
    """Mark a single notification as read after verifying recipient ownership."""
    nid = _coerce_oid(notification_id, "notification_id")
    rid = _coerce_oid(recipient_id, "recipient_id")
    try:
        db = mongo.get_db()
        updated = db[NOTIFICATIONS_COLLECTION].find_one_and_update(
            {"_id": nid, "recipient_id": rid},
            {"$set": {"is_read": True}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            raise NotFoundError(message="Notification not found.", code="NOTIFICATION_NOT_FOUND")
        return updated
    except NotFoundError:
        raise
    except PyMongoError as exc:
        logger.warning("Failed to mark notification read", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to update notification.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def mark_all_notifications_read_record(recipient_id: ObjectId | str) -> int:
    """Mark all unread notifications for recipient_id as read."""
    rid = _coerce_oid(recipient_id, "recipient_id")
    try:
        db = mongo.get_db()
        res = db[NOTIFICATIONS_COLLECTION].update_many(
            {"recipient_id": rid, "is_read": False},
            {"$set": {"is_read": True}},
        )
        return int(res.modified_count)
    except PyMongoError as exc:
        logger.warning("Failed to mark all notifications read", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to update notifications.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
