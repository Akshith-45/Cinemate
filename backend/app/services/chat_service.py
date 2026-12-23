"""Unified messaging, conversation, and participant management service (Stage 1)."""

from __future__ import annotations

from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument

from app.extensions import mongo
from app.models import (
    CONVERSATION_MEMBERS_COLLECTION,
    CONVERSATIONS_COLLECTION,
    MESSAGES_COLLECTION,
    USER_COLLECTION,
    utc_now,
    add_members_to_group_record,
    create_group_conversation_record,
    create_message_record,
    edit_message_record,
    ensure_conversation_indexes,
    ensure_message_indexes,
    get_message_by_id,
    list_messages_paginated,
    remove_member_from_group_record,
    require_conversation_member,
    respond_to_direct_request_record,
    serialize_conversation,
    serialize_message,
    soft_delete_message_record,
    toggle_message_reaction_record,
    update_group_conversation_record,
    update_group_member_role_record,
    update_member_read_state_record,
    upsert_direct_conversation_record,
)
from app.services import cinebot_service, notification_service
from app.services.attachment_service import validate_attachments
from app.services.realtime_service import is_user_online, publish_chat_event, update_presence
from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    sanitize_plain_text,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
)


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    return value if isinstance(value, ObjectId) else validate_object_id(value, field_name)


def _require_active_users(user_oids: list[ObjectId]) -> dict[ObjectId, dict[str, Any]]:
    db = mongo.get_db()
    rows = list(
        db[USER_COLLECTION].find(
            {"_id": {"$in": user_oids}, "account_status": "active"},
            {"_id": 1, "username": 1, "display_name": 1, "profile_picture_url": 1, "avatar_url": 1},
        )
    )
    by_id = {row["_id"]: row for row in rows}
    missing = [str(uid) for uid in user_oids if uid not in by_id]
    if missing:
        raise NotFoundError(message="One or more target users were not found or are inactive.")
    return by_id


def _count_unread(conversation_id: ObjectId, user_id: ObjectId, member_doc: dict[str, Any] | None) -> int:
    db = mongo.get_db()
    ensure_message_indexes(db)
    query: dict[str, Any] = {
        "conversation_id": conversation_id,
        "sender_id": {"$ne": user_id},
        "deleted_at": None,
    }
    if member_doc and member_doc.get("last_read_message_id") is not None:
        query["_id"] = {"$gt": member_doc["last_read_message_id"]}
    elif member_doc and member_doc.get("last_read_at") is not None:
        query["created_at"] = {"$gt": member_doc["last_read_at"]}
    return int(db[MESSAGES_COLLECTION].count_documents(query))


def _safe_user_summary(author_doc: dict[str, Any] | None, *, fallback_id: str) -> dict[str, Any]:
    return build_safe_author_summary(author_doc) or {
        "id": fallback_id,
        "username": None,
        "display_name": "RAID User",
    }


def _ensure_direct_messaging_allowed(
    conv_doc: dict[str, Any],
    sender_oid: ObjectId | None = None,
    *,
    allow_first_pending: bool = False,
) -> None:
    if conv_doc.get("conversation_type") != "direct":
        return
    status = conv_doc.get("request_status") or "accepted"
    if status == "pending":
        if allow_first_pending and sender_oid is not None and conv_doc.get("requester_id") == sender_oid:
            if not conv_doc.get("initial_message_sent"):
                return
            raise AuthorizationError(
                message="Message request is pending acceptance. You can send additional messages once accepted."
            )
        raise AuthorizationError(message="Accept this message request before replying.")
    if status == "declined":
        raise AuthorizationError(message="This message request was declined.")


def _claim_pending_initial_message_slot(conv_doc: dict[str, Any], sender_oid: ObjectId) -> bool:
    """Atomically claim the single allowed initial message slot on a pending DM."""
    if conv_doc.get("conversation_type") != "direct":
        return False
    if (conv_doc.get("request_status") or "accepted") != "pending":
        return False

    db = mongo.get_db()
    now = utc_now()
    claimed = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {
            "_id": conv_doc["_id"],
            "conversation_type": "direct",
            "request_status": "pending",
            "requester_id": sender_oid,
            "initial_message_sent": {"$ne": True},
        },
        {
            "$set": {
                "initial_message_sent": True,
                "initial_message_claimed_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not claimed:
        raise AuthorizationError(
            message="Message request is pending acceptance. You can send additional messages once accepted."
        )
    # Guard legacy pending conversations created before initial_message_sent existed
    # (includes soft-deleted messages so deleting the first message never resets the limit).
    if db[MESSAGES_COLLECTION].count_documents({"conversation_id": conv_doc["_id"]}) > 0:
        raise AuthorizationError(
            message="Message request is pending acceptance. You can send additional messages once accepted."
        )
    return True


def _build_participant_summaries(
    participant_oids: list[ObjectId],
    authors_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for pid in participant_oids:
        summary = _safe_user_summary(authors_map.get(str(pid)), fallback_id=str(pid))
        summary["online"] = is_user_online(pid)
        summaries.append(summary)
    return summaries


def create_or_get_direct_conversation(
    current_user_id: ObjectId | str,
    target_user_id: ObjectId | str,
) -> tuple[dict[str, Any], bool]:
    """Create or return the unique 1:1 DM between current_user and target_user."""
    actor_oid = _coerce_oid(current_user_id, "current_user_id")
    target_oid = _coerce_oid(target_user_id, "target_user_id")
    if actor_oid == target_oid:
        raise ValidationError(message="Cannot start a direct conversation with yourself.")

    _require_active_users([actor_oid, target_oid])
    from app.models.block_model import is_blocked_between

    if is_blocked_between(actor_oid, target_oid):
        raise AuthorizationError(message="Messaging is unavailable for this user.", code="USER_BLOCKED")
    conv_doc, created = upsert_direct_conversation_record(actor_oid, target_oid)
    _, member_doc = require_conversation_member(conv_doc["_id"], actor_oid)
    authors = fetch_authors_by_ids([actor_oid, target_oid])
    participants = _build_participant_summaries(conv_doc.get("participant_ids") or [], authors)
    unread = _count_unread(conv_doc["_id"], actor_oid, member_doc)
    serialized = serialize_conversation(
        conv_doc,
        member_doc=member_doc,
        unread_count=unread,
        participants=participants,
    )
    if created and serialized.get("request_status") == "pending":
        try:
            actor_summary = _safe_user_summary(authors.get(str(actor_oid)), fallback_id=str(actor_oid))
            actor_name = actor_summary.get("display_name") or actor_summary.get("username") or "Someone"
            notification_service.create_notification(
                recipient_id=target_oid,
                sender_id=actor_oid,
                notification_type="message_request",
                related_resource_id=str(conv_doc["_id"]),
                related_resource_type="conversation",
                message=f"{actor_name} sent you a message request",
                metadata={"conversation_id": str(conv_doc["_id"])},
            )
        except Exception:
            pass
        publish_chat_event(
            conv_doc["_id"],
            "conversation.request_updated",
            {"conversation": serialized},
            actor_id=actor_oid,
        )
    return serialized, created


def create_group_conversation(
    creator_id: ObjectId | str,
    *,
    group_name: str,
    participant_ids: list[Any],
    group_icon: str | None = None,
) -> dict[str, Any]:
    """Create a group conversation with validated active participants."""
    creator_oid = _coerce_oid(creator_id, "creator_id")
    if not isinstance(participant_ids, list):
        raise ValidationError(message="participant_ids must be a list.")

    member_oids: list[ObjectId] = []
    seen: set[ObjectId] = {creator_oid}
    for raw in participant_ids:
        oid = _coerce_oid(raw, "participant_id")
        if oid not in seen:
            seen.add(oid)
            member_oids.append(oid)

    if len(member_oids) < 1:
        raise ValidationError(message="Group conversation requires at least one other participant.")
    if len(member_oids) > 49:
        raise ValidationError(message="Group conversation cannot exceed 50 participants.")

    _require_active_users([creator_oid, *member_oids])
    from app.models.block_model import is_blocked_between

    for m_oid in member_oids:
        if is_blocked_between(creator_oid, m_oid):
            raise AuthorizationError(message="Cannot add a blocked user to a group conversation.", code="USER_BLOCKED")
    conv_doc = create_group_conversation_record(
        creator_id=creator_oid,
        participant_ids=member_oids,
        group_name=group_name,
        group_icon=group_icon,
    )
    _, member_doc = require_conversation_member(conv_doc["_id"], creator_oid)
    all_pids = conv_doc.get("participant_ids") or []
    authors = fetch_authors_by_ids(all_pids)
    participants = _build_participant_summaries(all_pids, authors)
    return serialize_conversation(conv_doc, member_doc=member_doc, unread_count=0, participants=participants)


def list_user_conversations(
    user_id: ObjectId | str,
    *,
    page: int = 1,
    limit: int = 25,
) -> dict[str, Any]:
    """List conversations the authenticated user belongs to, ordered by recent activity."""
    uid = _coerce_oid(user_id, "user_id")
    safe_page = validate_pagination_page(page)
    safe_limit = int(validate_number_range(limit, field_name="limit", min_val=1, max_val=50, integer_only=True))

    db = mongo.get_db()
    ensure_conversation_indexes(db)
    update_presence(uid, online=True)

    query = {"participant_ids": uid, "conversation_type": {"$in": ["direct", "group"]}}
    total = int(db[CONVERSATIONS_COLLECTION].count_documents(query))
    skip = (safe_page - 1) * safe_limit
    docs = list(
        db[CONVERSATIONS_COLLECTION]
        .find(query)
        .sort([("last_message_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(safe_limit)
    )

    conv_ids = [d["_id"] for d in docs]
    member_rows = list(
        db[CONVERSATION_MEMBERS_COLLECTION].find({"conversation_id": {"$in": conv_ids}, "user_id": uid})
    )
    members_by_conv = {m["conversation_id"]: m for m in member_rows}

    all_pids: list[ObjectId] = []
    for d in docs:
        all_pids.extend(d.get("participant_ids") or [])
    authors = fetch_authors_by_ids(all_pids) if all_pids else {}

    items = []
    for d in docs:
        m = members_by_conv.get(d["_id"])
        participants = _build_participant_summaries(d.get("participant_ids") or [], authors)
        unread = _count_unread(d["_id"], uid, m)
        items.append(serialize_conversation(d, member_doc=m, unread_count=unread, participants=participants))

    return {
        "items": items,
        "page": safe_page,
        "limit": safe_limit,
        "total": total,
        "has_next": (skip + len(items)) < total,
    }


def get_conversation_details(conversation_id: ObjectId | str, user_id: ObjectId | str) -> dict[str, Any]:
    """Return a single authorized conversation with participant summaries."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, uid)
    all_pids = conv_doc.get("participant_ids") or []
    authors = fetch_authors_by_ids(all_pids)
    participants = _build_participant_summaries(all_pids, authors)
    unread = _count_unread(conv_doc["_id"], uid, member_doc)
    return serialize_conversation(conv_doc, member_doc=member_doc, unread_count=unread, participants=participants)


def add_group_participants(
    conversation_id: ObjectId | str,
    actor_id: ObjectId | str,
    participant_ids: list[Any],
) -> dict[str, Any]:
    """Add members to a group conversation (owner/admin only)."""
    actor_oid = _coerce_oid(actor_id, "actor_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, actor_oid)
    if conv_doc.get("conversation_type") != "group":
        raise ValidationError(message="Participants can only be added to group conversations.")
    if member_doc.get("role") not in {"owner", "admin"}:
        raise AuthorizationError(message="Only group owners or admins can add participants.")
    if not isinstance(participant_ids, list) or not participant_ids:
        raise ValidationError(message="participant_ids must be a non-empty list.")

    existing = set(conv_doc.get("participant_ids") or [])
    new_oids = [_coerce_oid(raw, "participant_id") for raw in participant_ids]
    unique_new = [oid for oid in dict.fromkeys(new_oids) if oid not in existing]
    if not unique_new:
        return get_conversation_details(conv_doc["_id"], actor_oid)
    if len(existing) + len(unique_new) > 50:
        raise ValidationError(message="Group conversation cannot exceed 50 participants.")

    _require_active_users(unique_new)
    from app.models.block_model import is_blocked_between

    for m_oid in unique_new:
        if is_blocked_between(actor_oid, m_oid):
            raise AuthorizationError(message="Cannot add a blocked user to a group conversation.", code="USER_BLOCKED")
    updated = add_members_to_group_record(conv_doc["_id"], unique_new)
    publish_chat_event(
        conv_doc["_id"],
        "conversation.members_added",
        {"added_user_ids": [str(x) for x in unique_new]},
        actor_id=actor_oid,
    )
    return get_conversation_details(updated["_id"], actor_oid)


def remove_group_participant(
    conversation_id: ObjectId | str,
    actor_id: ObjectId | str,
    target_user_id: ObjectId | str,
) -> dict[str, Any]:
    """Remove a participant from a group (owner/admin) or allow self-leave."""
    actor_oid = _coerce_oid(actor_id, "actor_id")
    target_oid = _coerce_oid(target_user_id, "target_user_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, actor_oid)
    if conv_doc.get("conversation_type") != "group":
        raise ValidationError(message="Participants can only be removed from group conversations.")
    if actor_oid != target_oid and member_doc.get("role") not in {"owner", "admin"}:
        raise AuthorizationError(message="Only group owners or admins can remove other participants.")
    if target_oid not in set(conv_doc.get("participant_ids") or []):
        raise NotFoundError(message="Participant not found in this conversation.")

    updated = remove_member_from_group_record(conv_doc["_id"], target_oid)
    publish_chat_event(
        conv_doc["_id"],
        "conversation.member_removed",
        {"removed_user_id": str(target_oid)},
        actor_id=actor_oid,
    )
    return {
        "conversation_id": str(updated["_id"]),
        "removed_user_id": str(target_oid),
        "participant_ids": [str(pid) for pid in (updated.get("participant_ids") or [])],
    }


def send_message(
    conversation_id: ObjectId | str,
    sender_id: ObjectId | str,
    *,
    content: str = "",
    attachments: Any = None,
    reply_to_id: str | None = None,
) -> dict[str, Any]:
    """Persist a message with validated attachments and broadcast via realtime service."""
    sender_oid = _coerce_oid(sender_id, "sender_id")
    conv_doc, _ = require_conversation_member(conversation_id, sender_oid)
    if conv_doc.get("conversation_type") == "direct":
        from app.models.block_model import is_blocked_between

        for pid in conv_doc.get("participant_ids") or []:
            if pid != sender_oid and is_blocked_between(sender_oid, pid):
                raise AuthorizationError(message="Messaging is unavailable for this user.", code="USER_BLOCKED")
    _ensure_direct_messaging_allowed(conv_doc, sender_oid, allow_first_pending=True)
    update_presence(sender_oid, online=True)

    validated_attachments = validate_attachments(attachments)
    clean_preview_text = sanitize_plain_text(str(content or ""), allow_newlines=True)
    if not clean_preview_text and not validated_attachments:
        raise ValidationError(
            message="Message must contain text or at least one attachment.",
            errors={"content": "Message cannot be empty."},
        )

    reply_oid = None
    if reply_to_id:
        reply_oid = _coerce_oid(reply_to_id, "reply_to_id")
        # Ensure reply target belongs to the exact same conversation
        get_message_by_id(conv_doc["_id"], reply_oid)

    claimed_pending_slot = _claim_pending_initial_message_slot(conv_doc, sender_oid)
    try:
        msg_doc = create_message_record(
            conversation_id=conv_doc["_id"],
            context_type=conv_doc.get("conversation_type", "direct"),
            sender_id=sender_oid,
            content=content or "",
            attachments=validated_attachments,
            reply_to_id=reply_oid,
        )
    except Exception:
        if claimed_pending_slot:
            mongo.get_db()[CONVERSATIONS_COLLECTION].update_one(
                {"_id": conv_doc["_id"]},
                {"$set": {"initial_message_sent": False}, "$unset": {"initial_message_claimed_at": ""}},
            )
        raise
    update_member_read_state_record(conv_doc["_id"], sender_oid, last_read_message_id=msg_doc["_id"])

    authors = fetch_authors_by_ids([sender_oid])
    sender_summary = _safe_user_summary(authors.get(str(sender_oid)), fallback_id=str(sender_oid))
    serialized = serialize_message(msg_doc, sender_summary=sender_summary)

    publish_chat_event(
        conv_doc["_id"],
        "message.created",
        {"message": serialized},
        actor_id=sender_oid,
    )

    # Notify other participants via existing notification infrastructure (deduplicated per conversation)
    try:
        conv_type = conv_doc.get("conversation_type", "direct")
        notif_type = "group_message" if conv_type == "group" else "direct_message"
        sender_name = sender_summary.get("display_name") or sender_summary.get("username") or "Someone"
        notif_msg = (
            f"{sender_name} sent a message in {conv_doc.get('group_name') or 'a group'}"
            if conv_type == "group"
            else f"{sender_name} sent you a message"
        )
        for pid in conv_doc.get("participant_ids") or []:
            if pid != sender_oid:
                notification_service.create_notification(
                    recipient_id=pid,
                    sender_id=sender_oid,
                    notification_type=notif_type,
                    related_resource_id=str(conv_doc["_id"]),
                    related_resource_type="conversation",
                    message=notif_msg,
                    metadata={"conversation_id": str(conv_doc["_id"]), "message_id": serialized["id"]},
                )
    except Exception:
        pass

    # Optional CineBot trigger in Groups and Communities only (never DMs)
    try:
        cinebot_service.maybe_handle_message(
            conv_doc,
            actor_oid=sender_oid,
            content=content or "",
        )
    except Exception:
        pass

    return serialized


def list_conversation_messages(
    conversation_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    limit: int = 30,
    before_id: str | None = None,
) -> dict[str, Any]:
    """Return paginated chronological message history for an authorized member."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    safe_limit = int(validate_number_range(limit, field_name="limit", min_val=1, max_val=100, integer_only=True))
    before_oid = _coerce_oid(before_id, "before_id") if before_id else None

    docs, has_more, next_cursor = list_messages_paginated(
        conv_doc["_id"],
        limit=safe_limit,
        before_id=before_oid,
    )
    from app.services.poll_service import hydrate_polls_for_messages

    polls_by_id = hydrate_polls_for_messages(docs, uid)
    sender_oids = [d["sender_id"] for d in docs]
    authors = fetch_authors_by_ids(sender_oids) if sender_oids else {}
    items = [
        serialize_message(
            d,
            sender_summary=(
                dict(cinebot_service.CINEBOT_SENDER_SUMMARY)
                if d.get("is_bot")
                else _safe_user_summary(authors.get(str(d["sender_id"])), fallback_id=str(d["sender_id"]))
            ),
            poll=polls_by_id.get(d.get("poll_id")) if d.get("poll_id") else None,
        )
        for d in docs
    ]
    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor,
    }


def edit_message(
    conversation_id: ObjectId | str,
    message_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    content: str,
) -> dict[str, Any]:
    """Edit a message (sender only) and broadcast update event."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    _ensure_direct_messaging_allowed(conv_doc)
    existing = get_message_by_id(conv_doc["_id"], message_id)
    if existing["sender_id"] != uid:
        raise AuthorizationError(message="You can only edit your own messages.")

    updated = edit_message_record(conv_doc["_id"], existing["_id"], content=content)
    authors = fetch_authors_by_ids([uid])
    serialized = serialize_message(
        updated,
        sender_summary=_safe_user_summary(authors.get(str(uid)), fallback_id=str(uid)),
    )
    publish_chat_event(conv_doc["_id"], "message.updated", {"message": serialized}, actor_id=uid)
    return serialized


def delete_message(
    conversation_id: ObjectId | str,
    message_id: ObjectId | str,
    user_id: ObjectId | str,
) -> dict[str, Any]:
    """Soft-delete a message (sender or group owner/admin/moderator)."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, uid)
    existing = get_message_by_id(conv_doc["_id"], message_id)
    is_moderator = member_doc.get("role") in {"owner", "admin", "moderator"}
    if existing["sender_id"] != uid and not is_moderator:
        raise AuthorizationError(message="You do not have permission to delete this message.")

    updated = soft_delete_message_record(conv_doc["_id"], existing["_id"])
    serialized = serialize_message(updated)
    publish_chat_event(
        conv_doc["_id"],
        "message.deleted",
        {"message_id": serialized["id"], "conversation_id": serialized["conversation_id"]},
        actor_id=uid,
    )
    return serialized


def toggle_message_reaction(
    conversation_id: ObjectId | str,
    message_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    emoji: str,
) -> dict[str, Any]:
    """Toggle an emoji reaction on a message and broadcast realtime event."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    _ensure_direct_messaging_allowed(conv_doc)
    msg_oid = _coerce_oid(message_id, "message_id")
    updated, added = toggle_message_reaction_record(
        conv_doc["_id"],
        msg_oid,
        uid,
        emoji=emoji,
    )
    authors = fetch_authors_by_ids([updated["sender_id"]])
    serialized = serialize_message(
        updated,
        sender_summary=_safe_user_summary(authors.get(str(updated["sender_id"])), fallback_id=str(updated["sender_id"])),
    )
    publish_chat_event(
        conv_doc["_id"],
        "message.reaction",
        {
            "message_id": serialized["id"],
            "conversation_id": serialized["conversation_id"],
            "reactions": serialized["reactions"],
            "user_id": str(uid),
            "emoji": emoji,
            "added": added,
        },
        actor_id=uid,
    )
    return {"message": serialized, "added": added}


def mark_conversation_read(
    conversation_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    message_id: str | None = None,
) -> dict[str, Any]:
    """Mark a conversation as read up to the specified or latest message."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    msg_oid = None
    if message_id:
        msg_doc = get_message_by_id(conv_doc["_id"], message_id)
        msg_oid = msg_doc["_id"]

    updated_member = update_member_read_state_record(
        conv_doc["_id"],
        uid,
        last_read_message_id=msg_oid,
    )
    publish_chat_event(
        conv_doc["_id"],
        "conversation.read",
        {
            "user_id": str(uid),
            "last_read_message_id": str(msg_oid) if msg_oid else None,
        },
        actor_id=uid,
    )
    return {
        "conversation_id": str(conv_doc["_id"]),
        "last_read_message_id": (
            str(updated_member["last_read_message_id"])
            if updated_member and updated_member.get("last_read_message_id")
            else None
        ),
    }


def list_authorized_conversation_ids(user_id: ObjectId | str) -> list[ObjectId]:
    """Return all DM, group, and joined-community channel ObjectIds the user can access."""
    from app.models.community_model import COMMUNITY_MEMBERS_COLLECTION, ensure_community_indexes

    uid = _coerce_oid(user_id, "user_id")
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    ensure_community_indexes(db)

    dm_rows = db[CONVERSATIONS_COLLECTION].find(
        {"participant_ids": uid, "conversation_type": {"$in": ["direct", "group"]}},
        {"_id": 1},
    )
    authorized = [r["_id"] for r in dm_rows]

    comm_rows = list(
        db[COMMUNITY_MEMBERS_COLLECTION].find(
            {"user_id": uid, "membership_status": "active"},
            {"community_id": 1},
        )
    )
    comm_ids = [c["community_id"] for c in comm_rows]
    if comm_ids:
        channel_rows = db[CONVERSATIONS_COLLECTION].find(
            {"conversation_type": "channel", "community_id": {"$in": comm_ids}},
            {"_id": 1},
        )
        authorized.extend(r["_id"] for r in channel_rows)
    return authorized


def list_message_requests(user_id: ObjectId | str) -> dict[str, Any]:
    """Return incoming pending and outgoing pending/declined DM requests for a user."""
    uid = _coerce_oid(user_id, "user_id")
    db = mongo.get_db()
    ensure_conversation_indexes(db)

    rows = list(
        db[CONVERSATIONS_COLLECTION]
        .find(
            {
                "conversation_type": "direct",
                "participant_ids": uid,
                "request_status": {"$in": ["pending", "declined"]},
            }
        )
        .sort([("requested_at", DESCENDING), ("created_at", DESCENDING)])
        .limit(50)
    )
    conv_ids = [d["_id"] for d in rows]
    member_rows = list(
        db[CONVERSATION_MEMBERS_COLLECTION].find({"conversation_id": {"$in": conv_ids}, "user_id": uid})
    )
    members_by_conv = {m["conversation_id"]: m for m in member_rows}
    all_pids: list[ObjectId] = []
    for d in rows:
        all_pids.extend(d.get("participant_ids") or [])
    authors = fetch_authors_by_ids(all_pids) if all_pids else {}

    incoming: list[dict[str, Any]] = []
    outgoing: list[dict[str, Any]] = []
    for d in rows:
        m = members_by_conv.get(d["_id"])
        participants = _build_participant_summaries(d.get("participant_ids") or [], authors)
        serialized = serialize_conversation(d, member_doc=m, unread_count=0, participants=participants)
        status = d.get("request_status")
        if d.get("recipient_id") == uid and status == "pending":
            incoming.append(serialized)
        elif d.get("requester_id") == uid:
            outgoing.append(serialized)

    return {"incoming": incoming, "outgoing": outgoing}


def respond_to_message_request(
    conversation_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    action: str,
) -> dict[str, Any]:
    """Accept or decline a pending DM request (recipient only)."""
    uid = _coerce_oid(user_id, "user_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, uid)
    if conv_doc.get("conversation_type") != "direct":
        raise ValidationError(message="Message requests apply only to direct conversations.")
    if conv_doc.get("recipient_id") != uid:
        raise AuthorizationError(message="Only the recipient can respond to this message request.")

    updated = respond_to_direct_request_record(conv_doc["_id"], action=action)
    all_pids = updated.get("participant_ids") or []
    authors = fetch_authors_by_ids(all_pids)
    participants = _build_participant_summaries(all_pids, authors)
    serialized = serialize_conversation(
        updated,
        member_doc=member_doc,
        unread_count=_count_unread(updated["_id"], uid, member_doc),
        participants=participants,
    )

    if action == "accept" and updated.get("requester_id"):
        try:
            actor_summary = _safe_user_summary(authors.get(str(uid)), fallback_id=str(uid))
            actor_name = actor_summary.get("display_name") or actor_summary.get("username") or "Someone"
            notification_service.create_notification(
                recipient_id=updated["requester_id"],
                sender_id=uid,
                notification_type="message_request_accepted",
                related_resource_id=str(updated["_id"]),
                related_resource_type="conversation",
                message=f"{actor_name} accepted your message request",
                metadata={"conversation_id": str(updated["_id"])},
            )
        except Exception:
            pass

    publish_chat_event(
        updated["_id"],
        "conversation.request_updated",
        {"conversation": serialized},
        actor_id=uid,
    )
    return serialized


def update_group_conversation(
    conversation_id: ObjectId | str,
    actor_id: ObjectId | str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update group name, icon, or CineBot setting (owner/admin only)."""
    actor_oid = _coerce_oid(actor_id, "actor_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, actor_oid)
    if conv_doc.get("conversation_type") != "group":
        raise ValidationError(message="Only group conversations can be updated here.")
    if member_doc.get("role") not in {"owner", "admin"}:
        raise AuthorizationError(message="Only group admins can update group settings.")

    updated = update_group_conversation_record(
        conv_doc["_id"],
        group_name=updates.get("group_name") if "group_name" in updates else None,
        group_icon=updates.get("group_icon") if "group_icon" in updates else None,
        cinebot_enabled=updates.get("cinebot_enabled") if "cinebot_enabled" in updates else None,
    )
    details = get_conversation_details(updated["_id"], actor_oid)
    publish_chat_event(
        updated["_id"],
        "conversation.updated",
        {"conversation": details},
        actor_id=actor_oid,
    )
    return details


def update_group_member_role(
    conversation_id: ObjectId | str,
    actor_id: ObjectId | str,
    target_user_id: ObjectId | str,
    *,
    role: str,
) -> dict[str, Any]:
    """Promote or demote a group member (owner only)."""
    actor_oid = _coerce_oid(actor_id, "actor_id")
    target_oid = _coerce_oid(target_user_id, "target_user_id")
    conv_doc, member_doc = require_conversation_member(conversation_id, actor_oid)
    if conv_doc.get("conversation_type") != "group":
        raise ValidationError(message="Member roles apply only to group conversations.")
    if member_doc.get("role") != "owner":
        raise AuthorizationError(message="Only the group creator can manage member roles.")
    if target_oid == actor_oid:
        raise ValidationError(message="Group owner cannot change their own role.")
    if target_oid not in set(conv_doc.get("participant_ids") or []):
        raise NotFoundError(message="User is not a member of this group.")

    updated_member = update_group_member_role_record(conv_doc["_id"], target_oid, role)
    return {
        "conversation_id": str(conv_doc["_id"]),
        "user_id": str(target_oid),
        "role": updated_member.get("role", "member"),
    }
