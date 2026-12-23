"""MongoDB community, membership, and membership-request models (Stage 3)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.validators import sanitize_plain_text, validate_object_id

COMMUNITIES_COLLECTION = "communities"
COMMUNITY_MEMBERS_COLLECTION = "community_members"
COMMUNITY_REQUESTS_COLLECTION = "community_membership_requests"

VALID_COMMUNITY_VISIBILITIES: frozenset[str] = frozenset({"public", "private"})
VALID_COMMUNITY_ROLES: frozenset[str] = frozenset({"owner", "moderator", "member"})


def slugify_channel_name(raw_name: str) -> str:
    cleaned = sanitize_plain_text(str(raw_name or ""), collapse_whitespace=True).lower()
    cleaned = re.sub(r"[^a-z0-9\s-]", "", cleaned)
    cleaned = re.sub(r"[\s_-]+", "-", cleaned).strip("-")
    return cleaned[:40]


def ensure_community_indexes(db: Database[Any]) -> None:
    """Create indexes for communities, members, and membership requests."""

    def _create(target_db: Database[Any]) -> None:
        target_db[COMMUNITIES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("visibility", ASCENDING), ("member_count", DESCENDING)],
                    name="idx_communities_visibility_members",
                ),
                IndexModel([("owner_id", ASCENDING)], name="idx_communities_owner"),
            ]
        )
        target_db[COMMUNITY_MEMBERS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("community_id", ASCENDING), ("user_id", ASCENDING)],
                    unique=True,
                    name="uq_community_members_comm_user",
                ),
                IndexModel(
                    [("user_id", ASCENDING), ("joined_at", DESCENDING)],
                    name="idx_community_members_user",
                ),
            ]
        )
        target_db[COMMUNITY_REQUESTS_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("community_id", ASCENDING), ("user_id", ASCENDING)],
                    unique=True,
                    name="uq_community_requests_comm_user",
                ),
                IndexModel(
                    [("community_id", ASCENDING), ("request_status", ASCENDING)],
                    name="idx_community_requests_status",
                ),
            ]
        )

    ensure_indexes_once(db, "communities_and_members", _create)


def serialize_community(
    doc: dict[str, Any],
    *,
    my_role: str | None = None,
    is_member: bool = False,
    request_status: str | None = None,
    channels: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    created_at = doc.get("created_at")
    updated_at = doc.get("updated_at")
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name", ""),
        "description": doc.get("description", ""),
        "icon": doc.get("icon", ""),
        "owner_id": str(doc["owner_id"]),
        "visibility": doc.get("visibility", "public"),
        "cinebot_enabled": bool(doc.get("cinebot_enabled", True)),
        "member_count": max(0, int(doc.get("member_count") or 0)),
        "is_member": is_member,
        "my_role": my_role,
        "request_status": request_status,
        "channels": channels if channels is not None else [],
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
        "updated_at": updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
    }


def create_community_record(
    *,
    owner_id: ObjectId,
    name: str,
    description: str = "",
    icon: str = "",
    visibility: str = "public",
) -> dict[str, Any]:
    db = mongo.get_db()
    ensure_community_indexes(db)

    clean_name = sanitize_plain_text(str(name or ""), collapse_whitespace=True)[:80]
    if len(clean_name) < 2:
        raise ValidationError(message="Community name must be at least 2 characters.")
    clean_desc = sanitize_plain_text(str(description or ""), allow_newlines=True)[:500]
    clean_icon = sanitize_plain_text(str(icon or ""), collapse_whitespace=True)[:300]
    vis = str(visibility or "public").strip().lower()
    if vis not in VALID_COMMUNITY_VISIBILITIES:
        raise ValidationError(message="Visibility must be 'public' or 'private'.")

    now = utc_now()
    doc: dict[str, Any] = {
        "name": clean_name,
        "description": clean_desc,
        "icon": clean_icon or clean_name[:2].upper(),
        "owner_id": owner_id,
        "visibility": vis,
        "member_count": 1,
        "created_at": now,
        "updated_at": now,
    }
    res = db[COMMUNITIES_COLLECTION].insert_one(doc)
    doc["_id"] = res.inserted_id

    db[COMMUNITY_MEMBERS_COLLECTION].insert_one(
        {
            "community_id": doc["_id"],
            "user_id": owner_id,
            "role": "owner",
            "membership_status": "active",
            "joined_at": now,
            "updated_at": now,
        }
    )
    return doc


def get_community_by_id(community_id: ObjectId | str) -> dict[str, Any]:
    oid = community_id if isinstance(community_id, ObjectId) else validate_object_id(community_id, "community_id")
    db = mongo.get_db()
    ensure_community_indexes(db)
    doc = db[COMMUNITIES_COLLECTION].find_one({"_id": oid})
    if not doc:
        raise NotFoundError(message="Community not found.")
    return doc


def get_community_member_record(community_id: ObjectId, user_id: ObjectId) -> dict[str, Any] | None:
    db = mongo.get_db()
    ensure_community_indexes(db)
    return db[COMMUNITY_MEMBERS_COLLECTION].find_one(
        {"community_id": community_id, "user_id": user_id, "membership_status": "active"}
    )


def add_community_member_record(
    community_id: ObjectId,
    user_id: ObjectId,
    *,
    role: str = "member",
) -> tuple[dict[str, Any], bool]:
    db = mongo.get_db()
    ensure_community_indexes(db)
    safe_role = role if role in VALID_COMMUNITY_ROLES else "member"
    now = utc_now()
    try:
        doc = {
            "community_id": community_id,
            "user_id": user_id,
            "role": safe_role,
            "membership_status": "active",
            "joined_at": now,
            "updated_at": now,
        }
        res = db[COMMUNITY_MEMBERS_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        db[COMMUNITIES_COLLECTION].update_one(
            {"_id": community_id},
            {"$inc": {"member_count": 1}, "$set": {"updated_at": now}},
        )
        return doc, True
    except DuplicateKeyError:
        existing = db[COMMUNITY_MEMBERS_COLLECTION].find_one(
            {"community_id": community_id, "user_id": user_id}
        )
        if not existing:
            raise
        return existing, False


def remove_community_member_record(community_id: ObjectId, user_id: ObjectId) -> bool:
    db = mongo.get_db()
    ensure_community_indexes(db)
    res = db[COMMUNITY_MEMBERS_COLLECTION].delete_one(
        {"community_id": community_id, "user_id": user_id}
    )
    if res.deleted_count > 0:
        db[COMMUNITIES_COLLECTION].update_one(
            {"_id": community_id, "member_count": {"$gt": 0}},
            {"$inc": {"member_count": -1}, "$set": {"updated_at": utc_now()}},
        )
        return True
    return False


def upsert_membership_request_record(community_id: ObjectId, user_id: ObjectId) -> dict[str, Any]:
    db = mongo.get_db()
    ensure_community_indexes(db)
    now = utc_now()
    existing = db[COMMUNITY_REQUESTS_COLLECTION].find_one(
        {"community_id": community_id, "user_id": user_id}
    )
    if existing and existing.get("request_status") == "pending":
        raise ConflictError(message="Membership request is already pending.")
    updated = db[COMMUNITY_REQUESTS_COLLECTION].find_one_and_update(
        {"community_id": community_id, "user_id": user_id},
        {
            "$set": {
                "request_status": "pending",
                "requested_at": now,
                "reviewed_by": None,
                "reviewed_at": None,
            }
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return updated
