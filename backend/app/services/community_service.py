"""Community, membership, request, role, and channel orchestration service (Stage 3)."""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, ReturnDocument

from app.extensions import mongo
from app.models import (
    COMMUNITIES_COLLECTION,
    COMMUNITY_MEMBERS_COLLECTION,
    COMMUNITY_REQUESTS_COLLECTION,
    CONVERSATION_MEMBERS_COLLECTION,
    CONVERSATIONS_COLLECTION,
    MESSAGES_COLLECTION,
    USER_COLLECTION,
    VALID_COMMUNITY_ROLES,
    VALID_COMMUNITY_VISIBILITIES,
    add_community_member_record,
    create_community_record,
    ensure_community_indexes,
    ensure_conversation_indexes,
    get_community_by_id,
    get_community_member_record,
    remove_community_member_record,
    serialize_community,
    slugify_channel_name,
    upsert_membership_request_record,
    utc_now,
)
from app.services import notification_service
from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_number_range, validate_object_id, validate_pagination_page


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    return value if isinstance(value, ObjectId) else validate_object_id(value, field_name)


def _require_community_member(community_id: ObjectId | str, user_id: ObjectId | str) -> tuple[dict[str, Any], dict[str, Any]]:
    comm = get_community_by_id(community_id)
    uid = _coerce_oid(user_id, "user_id")
    member = get_community_member_record(comm["_id"], uid)
    if not member:
        raise AuthorizationError(message="You are not a member of this community.")
    return comm, member


def _serialize_channel(doc: dict[str, Any], *, cinebot_enabled: bool | None = None) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "community_id": str(doc["community_id"]),
        "name": doc.get("channel_slug") or doc.get("group_name") or "general",
        "channel_slug": doc.get("channel_slug") or "general",
        "description": doc.get("channel_description") or "",
        "conversation_type": "channel",
        "cinebot_enabled": bool(cinebot_enabled if cinebot_enabled is not None else doc.get("cinebot_enabled", True)),
        "last_message_at": doc["last_message_at"].isoformat() if doc.get("last_message_at") else None,
        "created_at": doc["created_at"].isoformat() if doc.get("created_at") else None,
    }


def _create_channel_doc(
    *,
    community_id: ObjectId,
    creator_id: ObjectId,
    name: str,
    description: str = "",
) -> dict[str, Any]:
    db = mongo.get_db()
    ensure_conversation_indexes(db)
    slug = slugify_channel_name(name)
    if len(slug) < 2:
        raise ValidationError(message="Channel name must contain at least 2 letters or numbers.")

    existing = db[CONVERSATIONS_COLLECTION].find_one(
        {"conversation_type": "channel", "community_id": community_id, "channel_slug": slug}
    )
    if existing:
        raise ConflictError(message=f"Channel #{slug} already exists in this community.")

    now = utc_now()
    clean_desc = sanitize_plain_text(str(description or ""), collapse_whitespace=True)[:240]
    doc: dict[str, Any] = {
        "conversation_type": "channel",
        "direct_key": f"channel:{uuid4().hex}",
        "participant_ids": [],
        "creator_id": creator_id,
        "group_name": slug,
        "group_icon": None,
        "community_id": community_id,
        "channel_slug": slug,
        "channel_description": clean_desc,
        "last_message": None,
        "last_message_at": now,
        "created_at": now,
        "updated_at": now,
    }
    res = db[CONVERSATIONS_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


def list_community_channels(community_id: ObjectId | str, user_id: ObjectId | str) -> list[dict[str, Any]]:
    comm = get_community_by_id(community_id)
    uid = _coerce_oid(user_id, "user_id")
    member = get_community_member_record(comm["_id"], uid)
    if comm.get("visibility") == "private" and not member:
        raise AuthorizationError(message="Private community channels are restricted to members.")
    if not member:
        raise AuthorizationError(message="Join this community to access its channels.")

    db = mongo.get_db()
    ensure_conversation_indexes(db)
    rows = list(
        db[CONVERSATIONS_COLLECTION]
        .find({"conversation_type": "channel", "community_id": comm["_id"]})
        .sort([("created_at", ASCENDING)])
    )
    return [_serialize_channel(r) for r in rows]


def create_community(
    owner_id: ObjectId | str,
    *,
    name: str,
    description: str = "",
    icon: str = "",
    visibility: str = "public",
) -> dict[str, Any]:
    uid = _coerce_oid(owner_id, "owner_id")
    comm = create_community_record(
        owner_id=uid,
        name=name,
        description=description,
        icon=icon,
        visibility=visibility,
    )
    c1 = _create_channel_doc(
        community_id=comm["_id"],
        creator_id=uid,
        name="general",
        description="General community chat",
    )
    c2 = _create_channel_doc(
        community_id=comm["_id"],
        creator_id=uid,
        name="movie-talk",
        description="Discuss movies, TV shows, and theories",
    )
    return serialize_community(
        comm,
        my_role="owner",
        is_member=True,
        channels=[_serialize_channel(c1), _serialize_channel(c2)],
    )


def list_joined_communities(user_id: ObjectId | str) -> list[dict[str, Any]]:
    uid = _coerce_oid(user_id, "user_id")
    db = mongo.get_db()
    ensure_community_indexes(db)
    memberships = list(
        db[COMMUNITY_MEMBERS_COLLECTION]
        .find({"user_id": uid, "membership_status": "active"})
        .sort([("joined_at", ASCENDING)])
    )
    if not memberships:
        return []

    role_by_comm = {m["community_id"]: m.get("role", "member") for m in memberships}
    comm_ids = list(role_by_comm.keys())
    comms = list(db[COMMUNITIES_COLLECTION].find({"_id": {"$in": comm_ids}}))
    channels_all = list(
        db[CONVERSATIONS_COLLECTION]
        .find({"conversation_type": "channel", "community_id": {"$in": comm_ids}})
        .sort([("created_at", ASCENDING)])
    )
    channels_by_comm: dict[ObjectId, list[dict[str, Any]]] = {}
    for ch in channels_all:
        channels_by_comm.setdefault(ch["community_id"], []).append(_serialize_channel(ch))

    return [
        serialize_community(
            c,
            my_role=role_by_comm.get(c["_id"]),
            is_member=True,
            channels=channels_by_comm.get(c["_id"], []),
        )
        for c in comms
    ]


def discover_communities(
    user_id: ObjectId | str,
    *,
    query: str = "",
    page: int = 1,
    limit: int = 20,
) -> dict[str, Any]:
    uid = _coerce_oid(user_id, "user_id")
    safe_page = validate_pagination_page(page)
    safe_limit = int(validate_number_range(limit, field_name="limit", min_val=1, max_val=50, integer_only=True))

    db = mongo.get_db()
    ensure_community_indexes(db)

    # Never leak private communities in discovery
    mongo_query: dict[str, Any] = {"visibility": "public"}
    clean_q = sanitize_plain_text(str(query or ""), collapse_whitespace=True)[:80]
    if clean_q:
        escaped = re.escape(clean_q)
        mongo_query["$or"] = [
            {"name": {"$regex": escaped, "$options": "i"}},
            {"description": {"$regex": escaped, "$options": "i"}},
        ]

    total = int(db[COMMUNITIES_COLLECTION].count_documents(mongo_query))
    skip = (safe_page - 1) * safe_limit
    docs = list(
        db[COMMUNITIES_COLLECTION]
        .find(mongo_query)
        .sort([("member_count", DESCENDING), ("created_at", DESCENDING)])
        .skip(skip)
        .limit(safe_limit)
    )
    comm_ids = [d["_id"] for d in docs]
    member_rows = list(
        db[COMMUNITY_MEMBERS_COLLECTION].find(
            {"community_id": {"$in": comm_ids}, "user_id": uid, "membership_status": "active"}
        )
    )
    role_map = {m["community_id"]: m.get("role", "member") for m in member_rows}
    req_rows = list(
        db[COMMUNITY_REQUESTS_COLLECTION].find({"community_id": {"$in": comm_ids}, "user_id": uid})
    )
    req_map = {r["community_id"]: r.get("request_status") for r in req_rows}

    items = [
        serialize_community(
            d,
            my_role=role_map.get(d["_id"]),
            is_member=d["_id"] in role_map,
            request_status=req_map.get(d["_id"]),
        )
        for d in docs
    ]
    return {"items": items, "page": safe_page, "limit": safe_limit, "total": total, "has_next": (skip + len(items)) < total}


def get_community_details(community_id: ObjectId | str, user_id: ObjectId | str) -> dict[str, Any]:
    comm = get_community_by_id(community_id)
    uid = _coerce_oid(user_id, "user_id")
    member = get_community_member_record(comm["_id"], uid)
    if comm.get("visibility") == "private" and not member:
        raise AuthorizationError(message="This private community is restricted to members.")

    channels: list[dict[str, Any]] = []
    if member:
        channels = list_community_channels(comm["_id"], uid)

    db = mongo.get_db()
    req_doc = db[COMMUNITY_REQUESTS_COLLECTION].find_one({"community_id": comm["_id"], "user_id": uid})
    return serialize_community(
        comm,
        my_role=member.get("role") if member else None,
        is_member=bool(member),
        request_status=req_doc.get("request_status") if req_doc else None,
        channels=channels,
    )


def update_community(
    community_id: ObjectId | str,
    actor_id: ObjectId | str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only community owners or moderators can edit community settings.")
    if member.get("role") != "owner" and any(k in updates for k in ("name", "description", "icon", "visibility")):
        raise AuthorizationError(message="Only the community owner can edit community profile or visibility.")

    set_fields: dict[str, Any] = {"updated_at": utc_now()}
    if "name" in updates:
        clean_name = sanitize_plain_text(str(updates.get("name") or ""), collapse_whitespace=True)[:80]
        if len(clean_name) < 2:
            raise ValidationError(message="Community name must be at least 2 characters.")
        set_fields["name"] = clean_name
    if "description" in updates:
        set_fields["description"] = sanitize_plain_text(str(updates.get("description") or ""), allow_newlines=True)[:500]
    if "icon" in updates:
        set_fields["icon"] = sanitize_plain_text(str(updates.get("icon") or ""), collapse_whitespace=True)[:300]
    if "visibility" in updates:
        vis = str(updates.get("visibility") or "").strip().lower()
        if vis not in VALID_COMMUNITY_VISIBILITIES:
            raise ValidationError(message="Visibility must be 'public' or 'private'.")
        set_fields["visibility"] = vis
    if "cinebot_enabled" in updates:
        set_fields["cinebot_enabled"] = bool(updates.get("cinebot_enabled"))

    db = mongo.get_db()
    updated = db[COMMUNITIES_COLLECTION].find_one_and_update(
        {"_id": comm["_id"]},
        {"$set": set_fields},
        return_document=ReturnDocument.AFTER,
    )
    return get_community_details(updated["_id"], actor_id)


def delete_community(community_id: ObjectId | str, actor_id: ObjectId | str) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") != "owner":
        raise AuthorizationError(message="Only the community owner can delete the community.")

    db = mongo.get_db()
    channel_ids = [
        c["_id"]
        for c in db[CONVERSATIONS_COLLECTION].find(
            {"conversation_type": "channel", "community_id": comm["_id"]}, {"_id": 1}
        )
    ]
    if channel_ids:
        db[MESSAGES_COLLECTION].delete_many({"conversation_id": {"$in": channel_ids}})
        db[CONVERSATION_MEMBERS_COLLECTION].delete_many({"conversation_id": {"$in": channel_ids}})
        db[CONVERSATIONS_COLLECTION].delete_many({"_id": {"$in": channel_ids}})
    db[COMMUNITY_MEMBERS_COLLECTION].delete_many({"community_id": comm["_id"]})
    db[COMMUNITY_REQUESTS_COLLECTION].delete_many({"community_id": comm["_id"]})
    db[COMMUNITIES_COLLECTION].delete_one({"_id": comm["_id"]})
    return {"deleted": True, "community_id": str(comm["_id"])}


def join_public_community(community_id: ObjectId | str, user_id: ObjectId | str) -> dict[str, Any]:
    comm = get_community_by_id(community_id)
    uid = _coerce_oid(user_id, "user_id")
    if comm.get("visibility") != "public":
        raise AuthorizationError(message="Private communities require a membership request.")
    add_community_member_record(comm["_id"], uid, role="member")
    return get_community_details(comm["_id"], uid)


def leave_community(community_id: ObjectId | str, user_id: ObjectId | str) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, user_id)
    uid = _coerce_oid(user_id, "user_id")
    if member.get("role") == "owner":
        raise ValidationError(message="Owner cannot leave without transferring ownership or deleting the community.")
    remove_community_member_record(comm["_id"], uid)
    return {"left": True, "community_id": str(comm["_id"])}


def request_private_membership(community_id: ObjectId | str, user_id: ObjectId | str) -> dict[str, Any]:
    comm = get_community_by_id(community_id)
    uid = _coerce_oid(user_id, "user_id")
    if get_community_member_record(comm["_id"], uid):
        raise ConflictError(message="You are already a member of this community.")
    if comm.get("visibility") == "public":
        return join_public_community(comm["_id"], uid)

    req_doc = upsert_membership_request_record(comm["_id"], uid)

    # Notify owners & moderators
    try:
        db = mongo.get_db()
        staff = list(
            db[COMMUNITY_MEMBERS_COLLECTION].find(
                {"community_id": comm["_id"], "role": {"$in": ["owner", "moderator"]}, "membership_status": "active"}
            )
        )
        for st in staff:
            notification_service.create_notification(
                recipient_id=st["user_id"],
                sender_id=uid,
                notification_type="community_request",
                related_resource_id=str(comm["_id"]),
                related_resource_type="community",
                message=f"New membership request for {comm.get('name')}",
                metadata={"community_id": str(comm["_id"]), "request_id": str(req_doc["_id"])},
            )
    except Exception:
        pass

    return {
        "request": {
            "id": str(req_doc["_id"]),
            "community_id": str(comm["_id"]),
            "user_id": str(uid),
            "request_status": req_doc["request_status"],
        }
    }


def list_membership_requests(community_id: ObjectId | str, actor_id: ObjectId | str) -> list[dict[str, Any]]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can view membership requests.")

    db = mongo.get_db()
    rows = list(
        db[COMMUNITY_REQUESTS_COLLECTION]
        .find({"community_id": comm["_id"], "request_status": "pending"})
        .sort([("requested_at", ASCENDING)])
    )
    authors = fetch_authors_by_ids([r["user_id"] for r in rows]) if rows else {}
    return [
        {
            "id": str(r["_id"]),
            "community_id": str(r["community_id"]),
            "user_id": str(r["user_id"]),
            "user": build_safe_author_summary(authors.get(str(r["user_id"]))),
            "request_status": r["request_status"],
            "requested_at": r["requested_at"].isoformat() if r.get("requested_at") else None,
        }
        for r in rows
    ]


def review_membership_request(
    community_id: ObjectId | str,
    request_id: ObjectId | str,
    actor_id: ObjectId | str,
    *,
    action: str,
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can review membership requests.")

    norm_action = str(action or "").strip().lower()
    if norm_action not in {"approve", "reject"}:
        raise ValidationError(message="Action must be 'approve' or 'reject'.")

    req_oid = _coerce_oid(request_id, "request_id")
    actor_oid = _coerce_oid(actor_id, "actor_id")
    db = mongo.get_db()
    req_doc = db[COMMUNITY_REQUESTS_COLLECTION].find_one(
        {"_id": req_oid, "community_id": comm["_id"], "request_status": "pending"}
    )
    if not req_doc:
        raise NotFoundError(message="Pending membership request not found.")

    new_status = "approved" if norm_action == "approve" else "rejected"
    now = utc_now()
    db[COMMUNITY_REQUESTS_COLLECTION].update_one(
        {"_id": req_oid},
        {"$set": {"request_status": new_status, "reviewed_by": actor_oid, "reviewed_at": now}},
    )
    if new_status == "approved":
        add_community_member_record(comm["_id"], req_doc["user_id"], role="member")

    try:
        notification_service.create_notification(
            recipient_id=req_doc["user_id"],
            sender_id=actor_oid,
            notification_type=(
                "community_request_approved" if new_status == "approved" else "community_request_rejected"
            ),
            related_resource_id=str(comm["_id"]),
            related_resource_type="community",
            message=(
                f"Your request to join {comm.get('name')} was approved."
                if new_status == "approved"
                else f"Your request to join {comm.get('name')} was declined."
            ),
        )
    except Exception:
        pass

    return {"request_id": str(req_oid), "request_status": new_status, "community_id": str(comm["_id"])}


def invite_user_to_community(
    community_id: ObjectId | str,
    actor_id: ObjectId | str,
    target_user_id: ObjectId | str,
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can invite users.")

    target_oid = _coerce_oid(target_user_id, "user_id")
    actor_oid = _coerce_oid(actor_id, "actor_id")
    from app.models.block_model import is_blocked_between

    if is_blocked_between(actor_oid, target_oid):
        raise AuthorizationError(message="You cannot invite this user.")
    db = mongo.get_db()
    target_user = db[USER_COLLECTION].find_one({"_id": target_oid, "account_status": "active"})
    if not target_user:
        raise NotFoundError(message="Invited user not found or inactive.")

    add_community_member_record(comm["_id"], target_oid, role="member")
    try:
        notification_service.create_notification(
            recipient_id=target_oid,
            sender_id=actor_oid,
            notification_type="community_invite",
            related_resource_id=str(comm["_id"]),
            related_resource_type="community",
            message=f"You were added to the {comm.get('name')} community.",
        )
    except Exception:
        pass
    return {"invited": True, "community_id": str(comm["_id"]), "user_id": str(target_oid)}


def list_community_members(community_id: ObjectId | str, user_id: ObjectId | str) -> list[dict[str, Any]]:
    comm, _ = _require_community_member(community_id, user_id)
    db = mongo.get_db()
    rows = list(
        db[COMMUNITY_MEMBERS_COLLECTION]
        .find({"community_id": comm["_id"], "membership_status": "active"})
        .sort([("joined_at", ASCENDING)])
    )
    authors = fetch_authors_by_ids([r["user_id"] for r in rows]) if rows else {}
    return [
        {
            "user_id": str(r["user_id"]),
            "role": r.get("role", "member"),
            "user": build_safe_author_summary(authors.get(str(r["user_id"]))),
            "joined_at": r["joined_at"].isoformat() if r.get("joined_at") else None,
        }
        for r in rows
    ]


def update_member_role(
    community_id: ObjectId | str,
    actor_id: ObjectId | str,
    target_user_id: ObjectId | str,
    *,
    role: str,
) -> dict[str, Any]:
    comm, actor_member = _require_community_member(community_id, actor_id)
    if actor_member.get("role") != "owner":
        raise AuthorizationError(message="Only the community owner can change member roles.")
    new_role = str(role or "").strip().lower()
    if new_role not in VALID_COMMUNITY_ROLES:
        raise ValidationError(message="Invalid community role.")

    target_oid = _coerce_oid(target_user_id, "target_user_id")
    actor_oid = _coerce_oid(actor_id, "actor_id")
    target_member = get_community_member_record(comm["_id"], target_oid)
    if not target_member:
        raise NotFoundError(message="Target user is not a member of this community.")

    db = mongo.get_db()
    now = utc_now()
    if new_role == "owner":
        if target_oid == actor_oid:
            return {"user_id": str(target_oid), "role": "owner"}
        db[COMMUNITY_MEMBERS_COLLECTION].update_one(
            {"community_id": comm["_id"], "user_id": actor_oid},
            {"$set": {"role": "moderator", "updated_at": now}},
        )
        db[COMMUNITY_MEMBERS_COLLECTION].update_one(
            {"community_id": comm["_id"], "user_id": target_oid},
            {"$set": {"role": "owner", "updated_at": now}},
        )
        db[COMMUNITIES_COLLECTION].update_one(
            {"_id": comm["_id"]},
            {"$set": {"owner_id": target_oid, "updated_at": now}},
        )
        return {"user_id": str(target_oid), "role": "owner"}

    if target_oid == actor_oid:
        raise ValidationError(message="Owner cannot demote themselves without transferring ownership.")
    db[COMMUNITY_MEMBERS_COLLECTION].update_one(
        {"community_id": comm["_id"], "user_id": target_oid},
        {"$set": {"role": new_role, "updated_at": now}},
    )
    return {"user_id": str(target_oid), "role": new_role}


def remove_community_member(
    community_id: ObjectId | str,
    actor_id: ObjectId | str,
    target_user_id: ObjectId | str,
) -> dict[str, Any]:
    comm, actor_member = _require_community_member(community_id, actor_id)
    actor_role = actor_member.get("role")
    if actor_role not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can remove members.")

    target_oid = _coerce_oid(target_user_id, "target_user_id")
    actor_oid = _coerce_oid(actor_id, "actor_id")
    if target_oid == actor_oid:
        raise ValidationError(message="Use the leave endpoint to leave a community.")

    target_member = get_community_member_record(comm["_id"], target_oid)
    if not target_member:
        raise NotFoundError(message="Member not found in this community.")
    if target_member.get("role") == "owner":
        raise AuthorizationError(message="Cannot remove the community owner.")
    if actor_role == "moderator" and target_member.get("role") == "moderator":
        raise AuthorizationError(message="Moderators cannot remove other moderators.")

    remove_community_member_record(comm["_id"], target_oid)
    return {"removed": True, "user_id": str(target_oid), "community_id": str(comm["_id"])}


def create_channel(
    community_id: ObjectId | str,
    actor_id: ObjectId | str,
    *,
    name: str,
    description: str = "",
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can create channels.")
    actor_oid = _coerce_oid(actor_id, "actor_id")
    ch = _create_channel_doc(
        community_id=comm["_id"],
        creator_id=actor_oid,
        name=name,
        description=description,
    )
    return _serialize_channel(ch)


def update_channel(
    community_id: ObjectId | str,
    channel_id: ObjectId | str,
    actor_id: ObjectId | str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can update channels.")

    ch_oid = _coerce_oid(channel_id, "channel_id")
    db = mongo.get_db()
    ch = db[CONVERSATIONS_COLLECTION].find_one(
        {"_id": ch_oid, "community_id": comm["_id"], "conversation_type": "channel"}
    )
    if not ch:
        raise NotFoundError(message="Channel not found in this community.")

    set_fields: dict[str, Any] = {"updated_at": utc_now()}
    if "name" in updates:
        slug = slugify_channel_name(str(updates.get("name") or ""))
        if len(slug) < 2:
            raise ValidationError(message="Channel name must contain at least 2 letters or numbers.")
        dup = db[CONVERSATIONS_COLLECTION].find_one(
            {
                "_id": {"$ne": ch_oid},
                "conversation_type": "channel",
                "community_id": comm["_id"],
                "channel_slug": slug,
            }
        )
        if dup:
            raise ConflictError(message=f"Channel #{slug} already exists.")
        set_fields["channel_slug"] = slug
        set_fields["group_name"] = slug
    if "description" in updates:
        set_fields["channel_description"] = sanitize_plain_text(
            str(updates.get("description") or ""), collapse_whitespace=True
        )[:240]

    updated = db[CONVERSATIONS_COLLECTION].find_one_and_update(
        {"_id": ch_oid},
        {"$set": set_fields},
        return_document=ReturnDocument.AFTER,
    )
    return _serialize_channel(updated)


def delete_channel(
    community_id: ObjectId | str,
    channel_id: ObjectId | str,
    actor_id: ObjectId | str,
) -> dict[str, Any]:
    comm, member = _require_community_member(community_id, actor_id)
    if member.get("role") not in {"owner", "moderator"}:
        raise AuthorizationError(message="Only owners and moderators can delete channels.")

    ch_oid = _coerce_oid(channel_id, "channel_id")
    db = mongo.get_db()
    count = int(
        db[CONVERSATIONS_COLLECTION].count_documents(
            {"conversation_type": "channel", "community_id": comm["_id"]}
        )
    )
    if count <= 1:
        raise ValidationError(message="Community must retain at least one text channel.")

    res = db[CONVERSATIONS_COLLECTION].delete_one(
        {"_id": ch_oid, "community_id": comm["_id"], "conversation_type": "channel"}
    )
    if res.deleted_count == 0:
        raise NotFoundError(message="Channel not found in this community.")
    db[MESSAGES_COLLECTION].delete_many({"conversation_id": ch_oid})
    db[CONVERSATION_MEMBERS_COLLECTION].delete_many({"conversation_id": ch_oid})
    return {"deleted": True, "channel_id": str(ch_oid)}
