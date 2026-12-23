"""Social networking service: follow/unfollow, user search, and compatibility-driven friend discovery."""

from __future__ import annotations

import logging
import re
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    DEFAULT_PRIVACY_SETTINGS,
    USER_COLLECTION,
    USER_FOLLOWS_COLLECTION,
    accept_follow_request_record,
    cancel_follow_request_record,
    count_follow_stats,
    count_reviews,
    create_follow_record,
    create_follow_request_record,
    decline_follow_request_record,
    delete_follow_record,
    ensure_follow_indexes,
    get_follow_request_status,
    is_following_user,
    list_following_user_ids,
    list_incoming_follow_request_records,
    list_outgoing_follow_request_target_ids,
    serialize_user,
)
from app.services import compatibility_service
from app.utils.errors import AppError, AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    sanitize_plain_text,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
)

logger = logging.getLogger(__name__)


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def _validate_int_limit(value: Any, *, max_val: int) -> int:
    if isinstance(value, bool):
        raise ValidationError(message="Validation failed", errors={"limit": "limit must be an integer."})
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.isdigit():
            raise ValidationError(message="Validation failed", errors={"limit": "limit must be a positive integer."})
        value = int(stripped)
    return int(validate_number_range(value, field_name="limit", min_val=1, max_val=max_val, integer_only=True))


def _is_private_profile(user_doc: dict[str, Any]) -> bool:
    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(user_doc.get("privacy_settings") or {}),
    }
    return str(privacy.get("profile_visibility", "public")) == "private"


def _is_followers_only_profile(user_doc: dict[str, Any]) -> bool:
    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(user_doc.get("privacy_settings") or {}),
    }
    return str(privacy.get("profile_visibility", "public")) == "followers"


def _build_social_user_card(
    user_doc: dict[str, Any],
    *,
    viewer_oid: ObjectId,
    following_set: set[str] | None = None,
    outgoing_requests_set: set[str] | None = None,
    include_compatibility: bool = True,
) -> dict[str, Any]:
    """Serialize a discoverable user card with follow status and optional Phase 3.5 compatibility."""
    target_id = str(user_doc["_id"])
    is_following = (
        target_id in following_set
        if following_set is not None
        else is_following_user(viewer_oid, user_doc["_id"])
    )
    request_pending = (
        False
        if is_following
        else (
            target_id in outgoing_requests_set
            if outgoing_requests_set is not None
            else get_follow_request_status(viewer_oid, user_doc["_id"]) == "pending"
        )
    )
    follow_status = "following" if is_following else ("requested" if request_pending else "none")
    payload = serialize_user(user_doc, include_private=False, viewer_follows=is_following)
    privacy = {**DEFAULT_PRIVACY_SETTINGS, **(user_doc.get("privacy_settings") or {})}
    visibility = str(privacy.get("profile_visibility", "public"))
    can_view_details = visibility == "public" or is_following or str(viewer_oid) == target_id
    follow_counts = count_follow_stats(user_doc["_id"])
    reviews_count = (
        count_reviews(user_id=user_doc["_id"], include_removed=False)
        if can_view_details and bool(privacy.get("show_reviews", True))
        else None
    )
    payload["stats"] = {
        "reviews_count": reviews_count,
        "followers_count": follow_counts["followers_count"],
        "following_count": follow_counts["following_count"],
    }
    payload["is_following"] = is_following
    payload["request_pending"] = request_pending
    payload["follow_status"] = follow_status

    if include_compatibility and str(viewer_oid) != target_id and can_view_details:
        try:
            comp = compatibility_service.compare_user_tastes(viewer_oid, user_doc["_id"])
            payload["compatibility"] = {
                "compatibility_score": comp["compatibility_score"],
                "insufficient_overlap": comp["insufficient_overlap"],
                "shared_genres": comp["shared_genres"][:5],
                "shared_directors": comp["shared_directors"][:3],
                "shared_actors": comp["shared_actors"][:3],
                "common_watched_count": comp["common_watched_count"],
                "common_watched": comp["common_watched"][:3],
            }
        except (AppError, PyMongoError) as exc:
            logger.warning(
                "Compatibility lookup skipped for social card",
                extra={"target_user_id": target_id, "error_type": type(exc).__name__},
            )
            payload["compatibility"] = None
    return payload


def follow_user(follower_id: Any, target_user_id: Any) -> dict[str, Any]:
    """Follow a public user immediately, or create a pending follow request for a private user."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    if f_oid == t_oid:
        raise ValidationError(
            message="You cannot follow yourself.",
            errors={"target_user_id": "Self-follow is not allowed."},
        )

    from app.models.block_model import is_blocked_between

    if is_blocked_between(f_oid, t_oid):
        raise AuthorizationError(message="You cannot follow this user.", code="USER_BLOCKED")

    db = mongo.get_db()
    target_user = db[USER_COLLECTION].find_one({"_id": t_oid})
    if not target_user or target_user.get("account_status", "active") != "active":
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    from app.services import notification_service

    follower_doc = db[USER_COLLECTION].find_one({"_id": f_oid}, {"username": 1, "display_name": 1}) or {}
    actor_label = (
        f"@{follower_doc['username']}"
        if follower_doc.get("username")
        else (follower_doc.get("display_name") or "Someone")
    )

    if _is_private_profile(target_user):
        create_follow_request_record(f_oid, t_oid)
        notification_service.create_notification(
            recipient_id=t_oid,
            sender_id=f_oid,
            notification_type="follow_request",
            related_resource_id=str(f_oid),
            related_resource_type="user",
            message=f"{actor_label} requested to follow you.",
        )
        counts = count_follow_stats(t_oid)
        return {
            "target_user_id": str(t_oid),
            "is_following": False,
            "request_pending": True,
            "follow_status": "requested",
            "followers_count": counts["followers_count"],
            "following_count": counts["following_count"],
        }

    create_follow_record(f_oid, t_oid)
    notification_service.create_notification(
        recipient_id=t_oid,
        sender_id=f_oid,
        notification_type="new_follower",
        related_resource_id=str(f_oid),
        related_resource_type="user",
        message=f"{actor_label} started following you.",
    )
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(f_oid, categories={"social"})
    except Exception:
        pass
    counts = count_follow_stats(t_oid)
    return {
        "target_user_id": str(t_oid),
        "is_following": True,
        "request_pending": False,
        "follow_status": "following",
        "followers_count": counts["followers_count"],
        "following_count": counts["following_count"],
    }


def unfollow_user(follower_id: Any, target_user_id: Any) -> dict[str, Any]:
    """Unfollow a user or cancel an outgoing pending follow request."""
    f_oid = _coerce_oid(follower_id, "follower_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    if f_oid == t_oid:
        raise ValidationError(
            message="You cannot unfollow yourself.",
            errors={"target_user_id": "Self-follow is not allowed."},
        )

    delete_follow_record(f_oid, t_oid)
    cancel_follow_request_record(f_oid, t_oid)
    counts = count_follow_stats(t_oid)
    return {
        "target_user_id": str(t_oid),
        "is_following": False,
        "request_pending": False,
        "follow_status": "none",
        "followers_count": counts["followers_count"],
        "following_count": counts["following_count"],
    }


def list_incoming_follow_requests(
    user_id: Any,
    *,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List pending incoming follow requests for the authenticated user."""
    uid = _coerce_oid(user_id, "user_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=50)
    skip = (clean_page - 1) * clean_limit

    rows, total = list_incoming_follow_request_records(uid, skip=skip, limit=clean_limit)
    requester_oids = [r["requester_id"] for r in rows]
    db = mongo.get_db()
    user_docs = (
        list(db[USER_COLLECTION].find({"_id": {"$in": requester_oids}, "account_status": "active"}))
        if requester_oids
        else []
    )
    users_by_id = {doc["_id"]: doc for doc in user_docs}
    viewer_following = {str(x) for x in list_following_user_ids(uid)}
    outgoing_reqs = list_outgoing_follow_request_target_ids(uid)

    items = []
    for row in rows:
        u_doc = users_by_id.get(row["requester_id"])
        if not u_doc:
            continue
        card = _build_social_user_card(
            u_doc,
            viewer_oid=uid,
            following_set=viewer_following,
            outgoing_requests_set=outgoing_reqs,
            include_compatibility=False,
        )
        card["requested_at"] = row["created_at"].isoformat() if row.get("created_at") else None
        items.append(card)

    return {
        "items": items,
        "page": clean_page,
        "limit": clean_limit,
        "total": total,
        "has_next": (skip + len(rows)) < total,
    }


def accept_follow_request(target_user_id: Any, requester_id: Any) -> dict[str, Any]:
    """Accept an incoming follow request, creating the follow relationship and notifying requester."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    r_oid = _coerce_oid(requester_id, "requester_id")
    from app.models.block_model import is_blocked_between

    if is_blocked_between(t_oid, r_oid):
        raise AuthorizationError(message="Cannot accept follow request from a blocked user.", code="USER_BLOCKED")
    accepted = accept_follow_request_record(t_oid, r_oid)
    if not accepted:
        raise NotFoundError(message="Follow request not found.", code="FOLLOW_REQUEST_NOT_FOUND")

    db = mongo.get_db()
    target_doc = db[USER_COLLECTION].find_one({"_id": t_oid}, {"username": 1, "display_name": 1}) or {}
    actor_label = (
        f"@{target_doc['username']}"
        if target_doc.get("username")
        else (target_doc.get("display_name") or "Someone")
    )
    from app.services import notification_service

    notification_service.create_notification(
        recipient_id=r_oid,
        sender_id=t_oid,
        notification_type="follow_request_accepted",
        related_resource_id=str(t_oid),
        related_resource_type="user",
        message=f"{actor_label} accepted your follow request.",
    )
    counts = count_follow_stats(t_oid)
    return {
        "requester_id": str(r_oid),
        "accepted": True,
        "followers_count": counts["followers_count"],
        "following_count": counts["following_count"],
    }


def decline_follow_request(target_user_id: Any, requester_id: Any) -> dict[str, Any]:
    """Decline an incoming follow request without creating a follow edge."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    r_oid = _coerce_oid(requester_id, "requester_id")
    declined = decline_follow_request_record(t_oid, r_oid)
    if not declined:
        raise NotFoundError(message="Follow request not found.", code="FOLLOW_REQUEST_NOT_FOUND")
    counts = count_follow_stats(t_oid)
    return {
        "requester_id": str(r_oid),
        "declined": True,
        "followers_count": counts["followers_count"],
        "following_count": counts["following_count"],
    }


def list_followers(
    target_user_id: Any,
    *,
    viewer_id: Any,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List a user's followers with pagination while enforcing private profile visibility."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    v_oid = _coerce_oid(viewer_id, "viewer_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=50)

    db = mongo.get_db()
    ensure_follow_indexes(db)
    target_user = db[USER_COLLECTION].find_one({"_id": t_oid})
    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    if str(v_oid) != str(t_oid):
        from app.models.block_model import is_blocked_between

        if is_blocked_between(v_oid, t_oid):
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
        if _is_private_profile(target_user) and not is_following_user(v_oid, t_oid):
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if _is_followers_only_profile(target_user) and not is_following_user(v_oid, t_oid):
            raise AuthorizationError(
                message="This user's profile is visible to followers only.",
                code="FORBIDDEN_FOLLOWERS_ONLY",
            )

    try:
        query = {"following_id": t_oid}
        total = db[USER_FOLLOWS_COLLECTION].count_documents(query)
        skip = (clean_page - 1) * clean_limit
        edges = list(
            db[USER_FOLLOWS_COLLECTION]
            .find(query)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        follower_oids = [e["follower_id"] for e in edges]
        users_map = {
            str(u["_id"]): u
            for u in db[USER_COLLECTION].find({"_id": {"$in": follower_oids}, "account_status": "active"})
        }
        viewer_following = {str(uid) for uid in list_following_user_ids(v_oid)}
        outgoing_reqs = list_outgoing_follow_request_target_ids(v_oid)
        items = [
            _build_social_user_card(
                users_map[str(fid)],
                viewer_oid=v_oid,
                following_set=viewer_following,
                outgoing_requests_set=outgoing_reqs,
                include_compatibility=False,
            )
            for fid in follower_oids
            if str(fid) in users_map
        ]
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to list followers", extra={"error_type": type(exc).__name__})
        raise AppError(message="Unable to load followers.", status_code=503, code="DATABASE_UNAVAILABLE") from exc


def list_following(
    target_user_id: Any,
    *,
    viewer_id: Any,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List accounts followed by target_user_id with pagination and privacy checks."""
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    v_oid = _coerce_oid(viewer_id, "viewer_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=50)

    db = mongo.get_db()
    ensure_follow_indexes(db)
    target_user = db[USER_COLLECTION].find_one({"_id": t_oid})
    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    if str(v_oid) != str(t_oid):
        from app.models.block_model import is_blocked_between

        if is_blocked_between(v_oid, t_oid):
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
        if _is_private_profile(target_user) and not is_following_user(v_oid, t_oid):
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if _is_followers_only_profile(target_user) and not is_following_user(v_oid, t_oid):
            raise AuthorizationError(
                message="This user's profile is visible to followers only.",
                code="FORBIDDEN_FOLLOWERS_ONLY",
            )

    try:
        query = {"follower_id": t_oid}
        total = db[USER_FOLLOWS_COLLECTION].count_documents(query)
        skip = (clean_page - 1) * clean_limit
        edges = list(
            db[USER_FOLLOWS_COLLECTION]
            .find(query)
            .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        following_oids = [e["following_id"] for e in edges]
        users_map = {
            str(u["_id"]): u
            for u in db[USER_COLLECTION].find({"_id": {"$in": following_oids}, "account_status": "active"})
        }
        viewer_following = {str(uid) for uid in list_following_user_ids(v_oid)}
        outgoing_reqs = list_outgoing_follow_request_target_ids(v_oid)
        items = [
            _build_social_user_card(
                users_map[str(fid)],
                viewer_oid=v_oid,
                following_set=viewer_following,
                outgoing_requests_set=outgoing_reqs,
                include_compatibility=False,
            )
            for fid in following_oids
            if str(fid) in users_map
        ]
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to list following", extra={"error_type": type(exc).__name__})
        raise AppError(message="Unable to load following list.", status_code=503, code="DATABASE_UNAVAILABLE") from exc


def search_users(
    viewer_id: Any,
    *,
    query: Any = "",
    page: Any = 1,
    limit: Any = 12,
) -> dict[str, Any]:
    """Search or browse active non-private CineMate users with Phase 3.5 compatibility."""
    v_oid = _coerce_oid(viewer_id, "viewer_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=30)
    clean_q = sanitize_plain_text(query).strip()[:80] if isinstance(query, str) else ""

    try:
        db = mongo.get_db()
        from app.models.block_model import list_blocked_user_ids

        blocked_oids = list(list_blocked_user_ids(v_oid))
        mongo_query: dict[str, Any] = {
            "_id": {"$nin": [v_oid, *blocked_oids]},
            "account_status": "active",
            "role": {"$nin": ["admin", "system"]},
        }
        if clean_q:
            escaped = re.escape(clean_q)
            mongo_query["$or"] = [
                {"username": {"$regex": escaped, "$options": "i"}},
                {"display_name": {"$regex": escaped, "$options": "i"}},
            ]
        else:
            mongo_query["privacy_settings.profile_visibility"] = {"$ne": "private"}

        total = db[USER_COLLECTION].count_documents(mongo_query)
        skip = (clean_page - 1) * clean_limit
        docs = list(
            db[USER_COLLECTION]
            .find(mongo_query)
            .sort([("updated_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        viewer_following = {str(uid) for uid in list_following_user_ids(v_oid)}
        outgoing_reqs = list_outgoing_follow_request_target_ids(v_oid)
        items = [
            _build_social_user_card(
                doc,
                viewer_oid=v_oid,
                following_set=viewer_following,
                outgoing_requests_set=outgoing_reqs,
                include_compatibility=True,
            )
            for doc in docs
        ]
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to search users", extra={"error_type": type(exc).__name__})
        raise AppError(message="Unable to search users.", status_code=503, code="DATABASE_UNAVAILABLE") from exc


def get_suggested_friends(viewer_id: Any, *, limit: Any = 12) -> dict[str, Any]:
    """Recommend unfollowed active users ranked by Phase 3.5 taste compatibility."""
    v_oid = _coerce_oid(viewer_id, "viewer_id")
    clean_limit = _validate_int_limit(limit, max_val=24)

    try:
        db = mongo.get_db()
        from app.models.block_model import list_blocked_user_ids

        following_oids = list_following_user_ids(v_oid)
        blocked_oids = list(list_blocked_user_ids(v_oid))
        excluded = [v_oid, *following_oids, *blocked_oids]
        candidates = list(
            db[USER_COLLECTION]
            .find(
                {
                    "_id": {"$nin": excluded},
                    "account_status": "active",
                    "role": {"$nin": ["admin", "system"]},
                    "privacy_settings.profile_visibility": {"$ne": "private"},
                }
            )
            .sort([("updated_at", DESCENDING)])
            .limit(40)
        )

        viewer_following = {str(uid) for uid in following_oids}
        outgoing_reqs = list_outgoing_follow_request_target_ids(v_oid)
        scored_cards: list[dict[str, Any]] = []
        for doc in candidates:
            card = _build_social_user_card(
                doc,
                viewer_oid=v_oid,
                following_set=viewer_following,
                outgoing_requests_set=outgoing_reqs,
                include_compatibility=True,
            )
            scored_cards.append(card)

        scored_cards.sort(
            key=lambda c: (
                float((c.get("compatibility") or {}).get("compatibility_score", 0.0)),
                int((c.get("compatibility") or {}).get("common_watched_count", 0)),
                len((c.get("compatibility") or {}).get("shared_genres") or []),
            ),
            reverse=True,
        )
        return {"items": scored_cards[:clean_limit]}
    except PyMongoError as exc:
        logger.warning("Failed to generate suggested friends", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load friend suggestions.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def block_user(blocker_id: Any, target_user_id: Any, *, reason: str = "") -> dict[str, Any]:
    """Block target_user_id, sever existing follows/requests, and restrict direct messaging."""
    from app.models.block_model import create_block_record
    from app.models.conversation_model import CONVERSATIONS_COLLECTION, build_direct_key
    from app.models.follow_model import FOLLOW_REQUESTS_COLLECTION, USER_FOLLOWS_COLLECTION

    b_oid = _coerce_oid(blocker_id, "blocker_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    if b_oid == t_oid:
        raise ValidationError(message="You cannot block yourself.")

    db = mongo.get_db()
    target_user = db[USER_COLLECTION].find_one({"_id": t_oid})
    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    record = create_block_record(b_oid, t_oid, reason=reason)

    # Sever follow relationships and pending requests in both directions
    db[USER_FOLLOWS_COLLECTION].delete_many(
        {
            "$or": [
                {"follower_id": b_oid, "following_id": t_oid},
                {"follower_id": t_oid, "following_id": b_oid},
            ]
        }
    )
    db[FOLLOW_REQUESTS_COLLECTION].delete_many(
        {
            "$or": [
                {"requester_id": b_oid, "target_user_id": t_oid},
                {"requester_id": t_oid, "target_user_id": b_oid},
            ]
        }
    )

    # Restrict any existing 1:1 direct conversation between the two users
    direct_key = build_direct_key(b_oid, t_oid)
    db[CONVERSATIONS_COLLECTION].update_many(
        {"conversation_type": "direct", "direct_key": direct_key, "request_status": "pending"},
        {"$set": {"request_status": "declined", "responded_by": b_oid}},
    )

    return {
        "blocked": True,
        "target_user_id": str(t_oid),
        "block": record,
    }


def unblock_user(blocker_id: Any, target_user_id: Any) -> dict[str, Any]:
    """Remove an existing block created by blocker_id."""
    from app.models.block_model import delete_block_record

    b_oid = _coerce_oid(blocker_id, "blocker_id")
    t_oid = _coerce_oid(target_user_id, "target_user_id")
    removed = delete_block_record(b_oid, t_oid)
    return {
        "blocked": False,
        "unblocked": removed,
        "target_user_id": str(t_oid),
    }


def list_blocked_users(blocker_id: Any) -> dict[str, Any]:
    """Return users currently blocked by blocker_id."""
    from app.models.block_model import list_blocks_by_user

    b_oid = _coerce_oid(blocker_id, "blocker_id")
    blocks = list_blocks_by_user(b_oid)
    if not blocks:
        return {"items": [], "total": 0}

    target_oids = [_coerce_oid(b["blocked_id"], "blocked_id") for b in blocks]
    db = mongo.get_db()
    user_docs = list(db[USER_COLLECTION].find({"_id": {"$in": target_oids}}))
    users_by_id = {str(u["_id"]): u for u in user_docs}

    items = []
    for b in blocks:
        u_doc = users_by_id.get(b["blocked_id"])
        if not u_doc:
            continue
        items.append(
            {
                "id": str(u_doc["_id"]),
                "username": u_doc.get("username"),
                "display_name": u_doc.get("display_name"),
                "avatar_url": u_doc.get("avatar_url"),
                "blocked_at": b["created_at"].isoformat() if hasattr(b.get("created_at"), "isoformat") else b.get("created_at"),
            }
        )
    return {"items": items, "total": len(items)}
