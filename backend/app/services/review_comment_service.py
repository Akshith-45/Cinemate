"""Review comment and reply service layer enforcing privacy, moderation, and ownership."""

from __future__ import annotations

from typing import Any

from app.models import (
    count_review_comments,
    create_comment as create_comment_record,
    get_comment_by_id,
    get_review_by_id,
    get_user_liked_comment_ids,
    like_comment_record,
    list_replies_for_parents,
    list_top_level_comments,
    remove_comment as remove_comment_record,
    unlike_comment_record,
    update_comment as update_comment_record,
)
from app.services.review_service import (
    build_safe_author_summary,
    ensure_review_accessible,
    fetch_authors_by_ids,
)
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    check_no_nosql_operators,
    validate_comment_body,
    validate_number_range,
    validate_object_id,
)

_COMMENT_CREATE_ALLOWED_FIELDS: frozenset[str] = frozenset({"body", "parent_comment_id"})
_COMMENT_UPDATE_ALLOWED_FIELDS: frozenset[str] = frozenset({"body"})
_COMMENT_FILTER_ALLOWED_KEYS: frozenset[str] = frozenset({"limit", "skip", "page"})


def _validate_comment_create_payload(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError(errors={"comment": "Comment payload must be a JSON object."})

    check_no_nosql_operators(data, path="comment")

    if "likes_count" in data:
        raise ValidationError(
            errors={"likes_count": "likes_count cannot be set or modified directly."}
        )
    if "user_id" in data:
        raise ValidationError(
            errors={"user_id": "user_id cannot be set from the request payload."}
        )

    unexpected = sorted(set(data.keys()) - _COMMENT_CREATE_ALLOWED_FIELDS)
    if unexpected:
        raise ValidationError(
            errors={key: "Field is not permitted on comment payload." for key in unexpected}
        )

    cleaned_body = validate_comment_body(data.get("body"))
    parent_id = data.get("parent_comment_id")
    if parent_id is not None and not isinstance(parent_id, str):
        raise ValidationError(
            errors={"parent_comment_id": "parent_comment_id must be a valid comment ID string."}
        )

    return {
        "body": cleaned_body,
        "parent_comment_id": parent_id.strip() if isinstance(parent_id, str) and parent_id.strip() else None,
    }


def _validate_comment_update_payload(data: Any) -> str:
    if not isinstance(data, dict):
        raise ValidationError(errors={"comment": "Comment payload must be a JSON object."})

    check_no_nosql_operators(data, path="comment")

    if "likes_count" in data:
        raise ValidationError(
            errors={"likes_count": "likes_count cannot be set or modified directly."}
        )
    if "user_id" in data:
        raise ValidationError(
            errors={"user_id": "user_id cannot be set from the request payload."}
        )

    unexpected = sorted(set(data.keys()) - _COMMENT_UPDATE_ALLOWED_FIELDS)
    if unexpected:
        raise ValidationError(
            errors={key: "Field is not permitted on comment update." for key in unexpected}
        )

    return validate_comment_body(data.get("body"))


def _get_accessible_review(review_id: Any, viewer_user_id: Any = None) -> dict[str, Any]:
    review = get_review_by_id(review_id, include_removed=False)
    if review is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    ensure_review_accessible(review, viewer_user_id)
    return review


def create_comment(
    user_id: Any,
    review_id: Any,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Post a top-level comment or reply on an accessible active review."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    cleaned = _validate_comment_create_payload(data)

    parent_review = _get_accessible_review(rid, uid)

    created = create_comment_record(
        review_id=rid,
        user_id=uid,
        body=cleaned["body"],
        parent_comment_id=cleaned["parent_comment_id"],
    )
    authors = fetch_authors_by_ids([created["user_id"]])
    created["author"] = build_safe_author_summary(authors.get(created["user_id"]))
    created["liked_by_me"] = False

    from app.services import notification_service

    actor = created["author"] or {}
    actor_label = f"@{actor['username']}" if actor.get("username") else (actor.get("display_name") or "Someone")
    snap = parent_review.get("movie_snapshot") or {}
    title_label = snap.get("title") or "a title"
    notification_service.create_notification(
        recipient_id=parent_review["user_id"],
        sender_id=uid,
        notification_type="review_commented",
        related_resource_id=str(rid),
        related_resource_type="review",
        message=f"{actor_label} commented on your review of {title_label}.",
        metadata={"tmdb_id": parent_review.get("tmdb_id"), "media_type": parent_review.get("media_type")},
    )
    return created


def list_comments(
    review_id: Any,
    filters: dict[str, Any] | None = None,
    *,
    viewer_user_id: Any = None,
) -> dict[str, Any]:
    """List paginated active top-level comments and nested replies for an accessible review."""
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )
    viewer_oid = (
        validate_object_id(
            str(viewer_user_id) if not isinstance(viewer_user_id, str) else viewer_user_id,
            "user_id",
        )
        if viewer_user_id is not None
        else None
    )

    limit = 20
    skip = 0
    if filters is not None:
        if not isinstance(filters, dict):
            raise ValidationError(errors={"filters": "filters must be a dictionary."})
        check_no_nosql_operators(filters, path="filters")
        unexpected = sorted(set(filters.keys()) - _COMMENT_FILTER_ALLOWED_KEYS)
        if unexpected:
            raise ValidationError(
                errors={key: "Unsupported filter parameter." for key in unexpected}
            )
        limit = int(
            validate_number_range(
                filters.get("limit", 20),
                "limit",
                min_val=1,
                max_val=100,
                integer_only=True,
            )
        )
        if filters.get("skip") is not None:
            skip = int(
                validate_number_range(
                    filters["skip"],
                    "skip",
                    min_val=0,
                    max_val=100_000,
                    integer_only=True,
                )
            )
        elif filters.get("page") is not None:
            page = int(
                validate_number_range(
                    filters["page"],
                    "page",
                    min_val=1,
                    max_val=500,
                    integer_only=True,
                )
            )
            skip = (page - 1) * limit

    _get_accessible_review(rid, viewer_oid)

    top_level = list_top_level_comments(rid, limit=limit, skip=skip)
    top_ids = [comment["id"] for comment in top_level]
    replies = list_replies_for_parents(top_ids)
    counts = count_review_comments(rid)

    all_comments = top_level + replies
    authors_map = fetch_authors_by_ids([c["user_id"] for c in all_comments])
    liked_ids = (
        get_user_liked_comment_ids(viewer_oid, [c["id"] for c in all_comments])
        if viewer_oid is not None
        else set()
    )

    replies_by_parent: dict[str, list[dict[str, Any]]] = {}
    for reply in replies:
        reply["author"] = build_safe_author_summary(authors_map.get(reply["user_id"]))
        reply["liked_by_me"] = reply["id"] in liked_ids
        parent_key = reply["parent_comment_id"] or ""
        replies_by_parent.setdefault(parent_key, []).append(reply)

    for comment in top_level:
        comment["author"] = build_safe_author_summary(authors_map.get(comment["user_id"]))
        comment["liked_by_me"] = comment["id"] in liked_ids
        comment_replies = replies_by_parent.get(comment["id"], [])
        comment["replies"] = comment_replies
        comment["replies_count"] = len(comment_replies)

    return {
        "review_id": str(rid),
        "items": top_level,
        "count": len(top_level),
        "top_level_comments": counts["top_level_comments"],
        "total_comments": counts["total_comments"],
        "limit": limit,
        "skip": skip,
    }


def update_comment(
    user_id: Any,
    comment_id: Any,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Edit a comment's body (strictly limited to the comment's original author)."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )
    cleaned_body = _validate_comment_update_payload(data)

    existing = get_comment_by_id(cid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    _get_accessible_review(existing["review_id"], uid)

    if existing["user_id"] != str(uid):
        raise AuthorizationError(
            message="You do not have permission to edit another user's comment."
        )

    updated = update_comment_record(cid, body=cleaned_body)
    authors = fetch_authors_by_ids([updated["user_id"]])
    updated["author"] = build_safe_author_summary(authors.get(updated["user_id"]))
    updated["liked_by_me"] = updated["id"] in get_user_liked_comment_ids(uid, [updated["id"]])
    return updated


def delete_comment(user_id: Any, comment_id: Any) -> dict[str, Any]:
    """Soft-remove a comment by its author or the parent review's owner (moderation)."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )

    existing = get_comment_by_id(cid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    parent_review = _get_accessible_review(existing["review_id"], uid)
    is_comment_owner = existing["user_id"] == str(uid)
    is_review_owner = parent_review["user_id"] == str(uid)
    if not (is_comment_owner or is_review_owner):
        raise AuthorizationError(
            message="You do not have permission to delete this comment."
        )

    removed = remove_comment_record(cid)
    removed["moderated_by_review_owner"] = bool(is_review_owner and not is_comment_owner)
    return removed


def like_comment(user_id: Any, comment_id: Any) -> dict[str, Any]:
    """Like an active comment on an accessible review without duplicate likes."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )

    existing = get_comment_by_id(cid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    _get_accessible_review(existing["review_id"], uid)
    return like_comment_record(cid, uid)


def unlike_comment(user_id: Any, comment_id: Any) -> dict[str, Any]:
    """Idempotently unlike an active comment on an accessible review."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    cid = validate_object_id(
        str(comment_id) if not isinstance(comment_id, str) else comment_id,
        "comment_id",
    )

    existing = get_comment_by_id(cid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active comment not found.", code="COMMENT_NOT_FOUND")

    _get_accessible_review(existing["review_id"], uid)
    return unlike_comment_record(cid, uid)
