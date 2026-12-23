"""MongoDB conversation and conversation-member models, indexes, and serialization."""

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
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_object_id

CONVERSATIONS_COLLECTION = "conversations"
CONVERSATION_MEMBERS_COLLECTION = "conversation_members"

VALID_CONVERSATION_TYPES: frozenset[str] = frozenset({"direct", "group", "channel"})
VALID_MEMBER_ROLES: frozenset[str] = frozenset({"owner", "admin", "moderator", "member"})


def build_direct_key(user_a: ObjectId | str, user_b: ObjectId | str) -> str:
    """Return a canonical deterministic key for a 1:1 direct conversation."""
    a = str(user_a)
    b = str(user_b)
    return f"{a}:{b}" if a <= b else f"{b}:{a}"


def ensure_conversation_indexes(db: Database[Any]) -> None:
    """Create indexes for conversations and conversation_members once per DB instance."""

    def _create(target_db: Database[Any]) -> None:
        target_db[CONVERSATIONS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("direct_key", ASCENDING)],
                    unique=True,
                    partialFilterExpression={"direct_key": {"$type": "string"}},
                    name="uq_conversations_direct_key",
                ),
                IndexModel(
                    [("participant_ids", ASCENDING), ("last_message_at", DESCENDING)],
                    name="idx_conversations_participants_last_msg",
                ),
                IndexModel(
                    [("community_id", ASCENDING), ("channel_slug", ASCENDING)],
                    name="idx_conversations_community_channel",
                ),
            ]
        )
        target_db[CONVERSATION_MEMBERS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("conversation_id", ASCENDING), ("user_id", ASCENDING)],
                    unique=True,
                    name="uq_conv_members_conv_user",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("joined_at", DESCENDING)],
                    name="idx_conv_members_user_joined",
                ),
            ]
        )

    ensure_indexes_once(db, "conversations_and_members", _create)


def _normalize_legacy_preview(raw_preview: str, message_type: str) -> str:
    text = str(raw_preview or "").strip()
    if message_type == "poll":
        return "Created a poll"
    upper = text.upper()
    if upper.startswith("[GIF]"):
        return "Sent a GIF"
    if upper.startswith("[MOVIE]"):
        return "Shared a movie"
    if upper.startswith("[TV]"):
        return "Shared a TV show"
    if upper.startswith("[LINK]") or upper.startswith("[ATTACHMENT]") or upper.startswith("[FILE]") or upper.startswith("[IMAGE]"):
        return "Sent an attachment"
    return text


def serialize_conversation(
    doc: dict[str, Any],
    *,
    member_doc: dict[str, Any] | None = None,
    unread_count: int = 0,
    participants: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Serialize a conversation document for API responses."""
    last_msg = doc.get("last_message")
    serialized_last = None
    if isinstance(last_msg, dict):
        lm_at = last_msg.get("created_at")
        lm_type = str(last_msg.get("message_type") or "text")
        serialized_last = {
            "message_id": str(last_msg.get("message_id")) if last_msg.get("message_id") else None,
            "sender_id": str(last_msg.get("sender_id")) if last_msg.get("sender_id") else None,
            "preview": _normalize_legacy_preview(last_msg.get("preview") or "", lm_type),
            "message_type": lm_type,
            "created_at": lm_at.isoformat() if isinstance(lm_at, datetime) else lm_at,
        }

    created_at = doc.get("created_at")
    updated_at = doc.get("updated_at")
    last_msg_at = doc.get("last_message_at")
    last_read_at = member_doc.get("last_read_at") if member_doc else None
    requested_at = doc.get("requested_at")
    responded_at = doc.get("responded_at")
    conv_type = doc.get("conversation_type", "direct")

    return {
        "id": str(doc["_id"]),
        "conversation_type": conv_type,
        "group_name": doc.get("group_name"),
        "group_icon": doc.get("group_icon"),
        "community_id": str(doc["community_id"]) if doc.get("community_id") else None,
        "channel_slug": doc.get("channel_slug"),
        "creator_id": str(doc["creator_id"]) if doc.get("creator_id") else None,
        "participant_ids": [str(pid) for pid in (doc.get("participant_ids") or [])],
        "participants": participants if participants is not None else [],
        "request_status": (doc.get("request_status") or "accepted") if conv_type == "direct" else None,
        "requester_id": str(doc["requester_id"]) if doc.get("requester_id") else None,
        "recipient_id": str(doc["recipient_id"]) if doc.get("recipient_id") else None,
        "requested_at": requested_at.isoformat() if isinstance(requested_at, datetime) else requested_at,
        "responded_at": responded_at.isoformat() if isinstance(responded_at, datetime) else responded_at,
        "cinebot_enabled": bool(doc.get("cinebot_enabled", True)) if conv_type in {"group", "channel"} else False,
        "last_message": serialized_last,
        "last_message_at": last_msg_at.isoformat() if isinstance(last_msg_at, datetime) else last_msg_at,
        "unread_count": max(0, int(unread_count)),
        "my_role": member_doc.get("role", "member") if member_doc else None,
        "last_read_message_id": (
            str(member_doc["last_read_message_id"])
            if member_doc and member_doc.get("last_read_message_id")
            else None
        ),
        "last_read_at": last_read_at.isoformat() if isinstance(last_read_at, datetime) else last_read_at,
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
        "updated_at": updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
    }


def upsert_direct_conversation_record(user_a: ObjectId, user_b: ObjectId) -> tuple[dict[str, Any], bool]:
    """Create or retrieve the unique 1:1 direct conversation between two users."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)

    direct_key = build_direct_key(user_a, user_b)
    existing = db[CONVERSATIONS_COLLECTION].find_one({"direct_key": direct_key})
    if existing:
        _ensure_member_records(db, existing["_id"], [(user_a, "member"), (user_b, "member")])
        # If the previous recipient initiates contact after declining, allow reopening as accepted
        if (
            existing.get("request_status") == "declined"
            and existing.get("recipient_id") == user_a
        ):
            now = utc_now()
            existing = db[CONVERSATIONS_COLLECTION].find_one_and_update(
                {"_id": existing["_id"]},
                {
                    "$set": {
                        "request_status": "accepted",
                        "responded_at": now,
                        "updated_at": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
            ) or existing
        return existing, False

    now = utc_now()
    doc: dict[str, Any] = {
        "conversation_type": "direct",
        "direct_key": direct_key,
        "participant_ids": [user_a, user_b],
        "creator_id": user_a,
        "requester_id": user_a,
        "recipient_id": user_b,
        "request_status": "pending",
        "initial_message_sent": False,
        "requested_at": now,
        "responded_at": None,
        "declined_at": None,
        "group_name": None,
        "group_icon": None,
        "community_id": None,
        "channel_slug": None,
        "last_message": None,
        "last_message_at": now,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = db[CONVERSATIONS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        _ensure_member_records(db, doc["_id"], [(user_a, "member"), (user_b, "member")])
        return doc, True
    except DuplicateKeyError:
        existing = db[CONVERSATIONS_COLLECTION].find_one({"direct_key": direct_key})
        if not existing:
            raise
        _ensure_member_records(db, existing["_id"], [(user_a, "member"), (user_b, "member")])
        return existing, False


def create_group_conversation_record(
    *,
    creator_id: ObjectId,
    participant_ids: list[ObjectId],
    group_name: str,
    group_icon: str | None = None,
) -> dict[str, Any]:
    """Create a group conversation and its member records."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)

    clean_name = sanitize_plain_text(str(group_name or ""), collapse_whitespace=True)[:80]
    if not clean_name:
        raise ValidationError(message="Group name is required.", errors={"group_name": "Group name is required."})

    unique_oids: list[ObjectId] = []
    seen: set[ObjectId] = set()
    for oid in [creator_id, *participant_ids]:
        if oid not in seen:
            seen.add(oid)
            unique_oids.append(oid)

    now = utc_now()
    doc: dict[str, Any] = {
        "conversation_type": "group",
        "direct_key": f"group:{uuid4().hex}",
        "participant_ids": unique_oids,
        "creator_id": creator_id,
        "group_name": clean_name,
        "group_icon": sanitize_plain_text(str(group_icon))[:300] if group_icon else None,
        "cinebot_enabled": True,
        "community_id": None,
        "channel_slug": None,
        "last_message": None,
        "last_message_at": now,
        "created_at": now,
        "updated_at": now,
    }
    res = db[CONVERSATIONS_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    role_pairs = [(oid, "owner" if oid == creator_id else "member") for oid in unique_oids]
    _ensure_member_records(db, doc["_id"], role_pairs)
    return doc


def _ensure_member_records(
    db: Database[Any],
    conversation_id: ObjectId,
    members: list[tuple[ObjectId, str]],
) -> None:
    now = utc_now()
    for uid, role in members:
        safe_role = role if role in VALID_MEMBER_ROLES else "member"
        try:
            db[CONVERSATION_MEMBERS_COLLECTION].update_one(
                {"conversation_id": conversation_id, "user_id": uid},
                {
                    "$setOnInsert": {
                        "conversation_id": conversation_id,
                        "user_id": uid,
                        "role": safe_role,
                        "joined_at": now,
                        "last_read_message_id": None,
                        "last_read_at": None,
                        "muted": False,
                        "updated_at": now,
                    }
                },
                upsert=True,
            )
        except DuplicateKeyError:
            pass


def get_conversation_by_id(conversation_id: ObjectId | str) -> dict[str, Any]:
    """Fetch a conversation by ID or raise NotFoundError."""
    oid = conversation_id if isinstance(conversation_id, ObjectId) else validate_object_id(conversation_id, "conversation_id")
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    doc = db[CONVERSATIONS_COLLECTION].find_one({"_id": oid})
    if not doc:
        raise NotFoundError(message="Conversation not found.")
    return doc


def get_member_record(conversation_id: ObjectId, user_id: ObjectId) -> dict[str, Any] | None:
    """Return the conversation_members document if user is a member."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    return db[CONVERSATION_MEMBERS_COLLECTION].find_one(
        {"conversation_id": conversation_id, "user_id": user_id}
    )


def require_conversation_member(
    conversation_id: ObjectId | str,
    user_id: ObjectId | str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (conversation_doc, member_doc) or raise NotFoundError / AuthorizationError."""
    conv = get_conversation_by_id(conversation_id)
    uid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    if conv.get("conversation_type") == "channel":
        from app.models.community_model import COMMUNITY_MEMBERS_COLLECTION, ensure_community_indexes

        db = mongo.get_db()
        ensure_community_indexes(db)
        comm_member = db[COMMUNITY_MEMBERS_COLLECTION].find_one(
            {
                "community_id": conv.get("community_id"),
                "user_id": uid,
                "membership_status": "active",
            }
        )
        if not comm_member:
            raise AuthorizationError(message="You do not have access to this community channel.")
        conv_member = get_member_record(conv["_id"], uid)
        if not conv_member:
            _ensure_member_records(db, conv["_id"], [(uid, comm_member.get("role", "member"))])
            conv_member = get_member_record(conv["_id"], uid) or {
                "conversation_id": conv["_id"],
                "user_id": uid,
                "role": comm_member.get("role", "member"),
            }
        else:
            conv_member = {**conv_member, "role": comm_member.get("role", "member")}
        return conv, conv_member

    member = get_member_record(conv["_id"], uid)
    if not member:
        raise AuthorizationError(message="You do not have access to this conversation.")
    return conv, member


def add_members_to_group_record(
    conversation_id: ObjectId,
    new_user_ids: list[ObjectId],
) -> dict[str, Any]:
    """Add new users to a group conversation and return the updated conversation."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    now = utc_now()
    _ensure_member_records(db, conversation_id, [(uid, "member") for uid in new_user_ids])
    updated = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {"_id": conversation_id},
        {
            "$addToSet": {"participant_ids": {"$each": new_user_ids}},
            "$set": {"updated_at": now},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Conversation not found.")
    return updated


def remove_member_from_group_record(
    conversation_id: ObjectId,
    target_user_id: ObjectId,
) -> dict[str, Any]:
    """Remove a user from a group conversation and return the updated conversation."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    now = utc_now()
    db[CONVERSATION_MEMBERS_COLLECTION].delete_one(
        {"conversation_id": conversation_id, "user_id": target_user_id}
    )
    updated = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {"_id": conversation_id},
        {
            "$pull": {"participant_ids": target_user_id},
            "$set": {"updated_at": now},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Conversation not found.")
    return updated


def update_member_read_state_record(
    conversation_id: ObjectId,
    user_id: ObjectId,
    *,
    last_read_message_id: ObjectId | None = None,
) -> dict[str, Any] | None:
    """Update a member's last_read_at and optional last_read_message_id."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    now = utc_now()
    updates: dict[str, Any] = {"last_read_at": now, "updated_at": now}
    if last_read_message_id is not None:
        updates["last_read_message_id"] = last_read_message_id
    return db[CONVERSATION_MEMBERS_COLLECTION].find_one_and_update(
        {"conversation_id": conversation_id, "user_id": user_id},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )


def update_group_conversation_record(
    conversation_id: ObjectId,
    *,
    group_name: str | None = None,
    group_icon: str | None = None,
    cinebot_enabled: bool | None = None,
) -> dict[str, Any]:
    """Update group metadata and settings."""
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    now = utc_now()
    set_fields: dict[str, Any] = {"updated_at": now}
    if group_name is not None:
        clean_name = sanitize_plain_text(str(group_name or ""), collapse_whitespace=True)[:80]
        if len(clean_name) < 1:
            raise ValidationError(message="Group name cannot be empty.")
        set_fields["group_name"] = clean_name
    if group_icon is not None:
        clean_icon = sanitize_plain_text(str(group_icon or ""), collapse_whitespace=True)[:300]
        set_fields["group_icon"] = clean_icon or None
    if cinebot_enabled is not None:
        set_fields["cinebot_enabled"] = bool(cinebot_enabled)

    updated = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {"_id": conversation_id, "conversation_type": "group"},
        {"$set": set_fields},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Group conversation not found.")
    return updated


def update_group_member_role_record(
    conversation_id: ObjectId,
    user_id: ObjectId,
    role: str,
) -> dict[str, Any]:
    """Update a group member's role (admin or member)."""
    if role not in {"admin", "member"}:
        raise ValidationError(message="Group role must be 'admin' or 'member'.")
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    updated = db[CONVERSATION_MEMBERS_COLLECTION].find_one_and_update(
        {"conversation_id": conversation_id, "user_id": user_id},
        {"$set": {"role": role, "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Group member not found.")
    return updated


def respond_to_direct_request_record(
    conversation_id: ObjectId,
    *,
    action: str,
) -> dict[str, Any]:
    """Transition a pending direct message request to accepted or declined."""
    if action not in {"accept", "decline"}:
        raise ValidationError(message="Action must be 'accept' or 'decline'.")
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    now = utc_now()
    new_status = "accepted" if action == "accept" else "declined"
    set_fields: dict[str, Any] = {
        "request_status": new_status,
        "responded_at": now,
        "updated_at": now,
    }
    if new_status == "declined":
        set_fields["declined_at"] = now

    updated = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {"_id": conversation_id, "conversation_type": "direct", "request_status": "pending"},
        {"$set": set_fields},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise ValidationError(message="This message request is no longer pending.")
    return updated
