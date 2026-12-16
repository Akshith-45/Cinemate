"""Notification creation, visibility validation, and retrieval service."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    NOTIFICATIONS_COLLECTION,
    USER_COLLECTION,
    ensure_notification_indexes,
    insert_notification_record,
    mark_all_notifications_read_record,
    mark_notification_read_record,
    serialize_notification,
)
from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
from app.utils.errors import AppError
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page

logger = logging.getLogger(__name__)


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def _validate_int_limit(value: Any, *, max_val: int) -> int:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            value = int(stripped)
    return int(validate_number_range(value, field_name="limit", min_val=1, max_val=max_val, integer_only=True))


def create_notification(
    *,
    recipient_id: Any,
    sender_id: Any,
    notification_type: str,
    related_resource_id: str,
    related_resource_type: str,
    message: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Create a notification safely, never notifying self and respecting active recipients."""
    try:
        rec_oid = _coerce_oid(recipient_id, "recipient_id")
        snd_oid = _coerce_oid(sender_id, "sender_id")
    except Exception:
        return None
    if rec_oid == snd_oid and notification_type not in {"achievement_unlocked", "challenge_completed"}:
        return None

    try:
        db = mongo.get_db()
        recipient = db[USER_COLLECTION].find_one({"_id": rec_oid, "account_status": "active"}, {"_id": 1})
        if not recipient:
            return None
        doc = insert_notification_record(
            recipient_id=rec_oid,
            sender_id=snd_oid,
            notification_type=notification_type,
            related_resource_id=str(related_resource_id),
            related_resource_type=related_resource_type,
            message=message,
            metadata=metadata,
        )
        return serialize_notification(doc) if doc else None
    except Exception as exc:
        logger.warning("Notification creation skipped", extra={"error_type": type(exc).__name__})
        return None


def get_unread_count(user_id: Any) -> int:
    """Return unread notification count for user_id."""
    uid = _coerce_oid(user_id, "user_id")
    try:
        db = mongo.get_db()
        ensure_notification_indexes(db)
        return int(db[NOTIFICATIONS_COLLECTION].count_documents({"recipient_id": uid, "is_read": False}))
    except PyMongoError as exc:
        logger.warning("Failed to count unread notifications", extra={"error_type": type(exc).__name__})
        return 0


def list_notifications(
    user_id: Any,
    *,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List chronological notifications for user_id with safe sender metadata."""
    uid = _coerce_oid(user_id, "user_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=50)

    try:
        db = mongo.get_db()
        ensure_notification_indexes(db)
        query = {"recipient_id": uid}
        total = db[NOTIFICATIONS_COLLECTION].count_documents(query)
        unread_count = db[NOTIFICATIONS_COLLECTION].count_documents({"recipient_id": uid, "is_read": False})
        skip = (clean_page - 1) * clean_limit
        docs = list(
            db[NOTIFICATIONS_COLLECTION]
            .find(query)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        items = [serialize_notification(d) for d in docs]
        authors_map = fetch_authors_by_ids([it["sender_id"] for it in items])
        for it in items:
            sender_doc = authors_map.get(it["sender_id"])
            it["sender"] = build_safe_author_summary(sender_doc)

        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "unread_count": int(unread_count),
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to list notifications", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load notifications.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def mark_read(user_id: Any, notification_id: Any) -> dict[str, Any]:
    """Mark one notification read for user_id and return updated unread_count."""
    doc = mark_notification_read_record(notification_id, user_id)
    return {
        "notification": serialize_notification(doc),
        "unread_count": get_unread_count(user_id),
    }


def mark_all_read(user_id: Any) -> dict[str, Any]:
    """Mark all notifications read for user_id."""
    modified = mark_all_notifications_read_record(user_id)
    return {
        "marked_count": modified,
        "unread_count": 0,
    }
