"""Review lifecycle, privacy enforcement, and like service layer."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId

from app.extensions import mongo
from app.models import (
    DEFAULT_PRIVACY_SETTINGS,
    USER_COLLECTION,
    count_comments_for_reviews,
    count_review_comments,
    count_reviews,
    create_review as create_review_record,
    get_active_user_review,
    get_review_by_id,
    get_user_liked_review_ids,
    get_verdict_by_id,
    get_verdicts_by_ids,
    is_following_user,
    like_review_record,
    list_reviews,
    list_verdicts,
    record_activity_event,
    remove_review as remove_review_record,
    unlike_review_record,
    update_review as update_review_record,
    validate_verdict_id,
)
from app.services import activity_service
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    check_no_nosql_operators,
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_review_body,
    validate_review_title,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

_REVIEW_ALLOWED_MUTATION_FIELDS: frozenset[str] = frozenset(
    {"title", "body", "contains_spoilers", "verdict_id"}
)
_REVIEW_LIST_FILTER_KEYS: frozenset[str] = frozenset({"limit", "skip", "page"})
_USER_REVIEW_LIST_FILTER_KEYS: frozenset[str] = frozenset(
    {"limit", "skip", "page", "media_type", "search"}
)


def _resolve_active_verdict_id(raw_verdict_id: Any) -> str | None:
    if raw_verdict_id is None or (isinstance(raw_verdict_id, str) and not raw_verdict_id.strip()):
        return None
    cleaned = validate_verdict_id(raw_verdict_id, "verdict_id")
    verdict = get_verdict_by_id(cleaned, active_only=True)
    if verdict is None:
        raise ValidationError(
            message="Validation failed",
            errors={"verdict_id": "Selected verdict is invalid or inactive."},
        )
    return cleaned


def _sync_taste_profile_after_review(user_id: ObjectId, tmdb_id: int, media_type: str) -> None:
    """Incrementally update the user's behavioural taste profile when a verdict/review changes."""
    try:
        from app.services import taste_profile_service

        taste_profile_service.apply_incremental_update(
            user_id,
            tmdb_id=tmdb_id,
            media_type=media_type,
            extract_missing_features=True,
        )
        from app.services import wrapped_service

        wrapped_service.invalidate_user_wrapped_cache(user_id)
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning(
            "Incremental taste-profile update skipped after review change",
            extra={"tmdb_id": tmdb_id, "media_type": media_type, "error_type": type(exc).__name__},
        )


def _enrich_reviews_metadata(
    items: list[dict[str, Any]],
    *,
    authors_map: dict[str, dict[str, Any]] | None = None,
    viewer_oid: ObjectId | None = None,
) -> list[dict[str, Any]]:
    if not items:
        return items
    if authors_map is None:
        authors_map = fetch_authors_by_ids([item["user_id"] for item in items])

    item_ids = [item["id"] for item in items]
    comment_counts = count_comments_for_reviews(item_ids)
    liked_ids = get_user_liked_review_ids(viewer_oid, item_ids) if viewer_oid is not None else set()
    verdict_ids = [item["verdict_id"] for item in items if isinstance(item.get("verdict_id"), str)]
    verdict_map = get_verdicts_by_ids(verdict_ids, include_inactive=True)

    for item in items:
        item["author"] = build_safe_author_summary(authors_map.get(item["user_id"]))
        item["comments_count"] = comment_counts.get(item["id"], 0)
        item["liked_by_me"] = item["id"] in liked_ids
        vid = item.get("verdict_id")
        item["verdict"] = verdict_map.get(vid) if isinstance(vid, str) else None
    return items


def _validate_review_payload(
    data: Any,
    *,
    is_create: bool,
    existing_verdict_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValidationError(errors={"review": "Review payload must be a JSON object."})

    check_no_nosql_operators(data, path="review")

    if "likes_count" in data:
        raise ValidationError(
            errors={"likes_count": "likes_count cannot be set or modified directly."}
        )

    unexpected = sorted(set(data.keys()) - _REVIEW_ALLOWED_MUTATION_FIELDS)
    if unexpected:
        raise ValidationError(
            errors={key: "Field is not permitted on review payload." for key in unexpected}
        )

    if is_create:
        cleaned: dict[str, Any] = {
            "title": validate_review_title(data.get("title", ""), required=False),
            "body": validate_review_body(data.get("body")),
            "contains_spoilers": data.get("contains_spoilers", False),
            "verdict_id": _resolve_active_verdict_id(data.get("verdict_id")),
        }
        if not isinstance(cleaned["contains_spoilers"], bool):
            raise ValidationError(
                errors={"contains_spoilers": "contains_spoilers must be a boolean."}
            )
        return cleaned

    updates: dict[str, Any] = {}
    if "title" in data:
        updates["title"] = validate_review_title(data["title"], required=False)
    if "body" in data:
        updates["body"] = validate_review_body(data["body"])
    if "contains_spoilers" in data:
        if not isinstance(data["contains_spoilers"], bool):
            raise ValidationError(
                errors={"contains_spoilers": "contains_spoilers must be a boolean."}
            )
        updates["contains_spoilers"] = data["contains_spoilers"]
    if "verdict_id" in data:
        raw_vid = data["verdict_id"]
        if raw_vid is None or (isinstance(raw_vid, str) and not raw_vid.strip()):
            updates["verdict_id"] = None
        else:
            candidate_vid = validate_verdict_id(raw_vid, "verdict_id")
            if candidate_vid == existing_verdict_id:
                updates["verdict_id"] = candidate_vid
            else:
                updates["verdict_id"] = _resolve_active_verdict_id(candidate_vid)

    if not updates:
        raise ValidationError(
            errors={"review": "Provide at least one review field to update."}
        )
    return updates


def fetch_authors_by_ids(user_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Batch-load user documents for privacy checks and safe public author summaries."""
    if not user_ids:
        return {}
    unique_oids: list[ObjectId] = []
    seen: set[str] = set()
    for uid in user_ids:
        if uid not in seen and ObjectId.is_valid(uid):
            seen.add(uid)
            unique_oids.append(ObjectId(uid))
    if not unique_oids:
        return {}

    db = mongo.get_db()
    cursor = db[USER_COLLECTION].find({"_id": {"$in": unique_oids}})
    return {str(doc["_id"]): doc for doc in cursor}


def build_safe_author_summary(author_doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a non-sensitive public author summary respecting profile privacy."""
    if not author_doc:
        return None
    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(author_doc.get("privacy_settings") or {}),
    }
    visibility = str(privacy.get("profile_visibility", "public"))
    summary: dict[str, Any] = {
        "id": str(author_doc["_id"]),
        "username": author_doc.get("username"),
        "display_name": author_doc.get("display_name", ""),
        "profile_visibility": visibility,
    }
    if visibility != "private":
        summary["profile_picture_url"] = author_doc.get("profile_picture_url", "")
    return summary


def is_review_visible_to_viewer(
    author_doc: dict[str, Any] | None,
    author_user_id: str,
    viewer_user_id: Any = None,
) -> bool:
    """Check whether a review author's privacy settings allow viewer access."""
    if viewer_user_id is not None and str(viewer_user_id) == str(author_user_id):
        return True
    if viewer_user_id is not None:
        from app.models.block_model import is_blocked_between

        if is_blocked_between(viewer_user_id, author_user_id):
            return False
    if author_doc is None:
        return True
    if author_doc.get("account_status", "active") != "active":
        return False

    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(author_doc.get("privacy_settings") or {}),
    }
    visibility = str(privacy.get("profile_visibility", "public"))
    if visibility == "private":
        return False
    if visibility == "followers":
        if viewer_user_id is None or not is_following_user(viewer_user_id, author_user_id):
            return False
    return bool(privacy.get("show_reviews", True))


def ensure_review_accessible(
    review: dict[str, Any],
    viewer_user_id: Any = None,
) -> dict[str, Any] | None:
    """Verify author privacy allows viewer access and return author doc if found."""
    authors = fetch_authors_by_ids([review["user_id"]])
    author_doc = authors.get(review["user_id"])
    if not is_review_visible_to_viewer(author_doc, review["user_id"], viewer_user_id):
        raise AuthorizationError(
            message="This review is not publicly accessible due to the author's privacy settings.",
            code="REVIEW_PRIVATE",
        )
    return author_doc


def create_review(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a single active review per user per media item and log a review event."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    cleaned = _validate_review_payload(data, is_create=True)
    activity_service.ensure_title_released_for_engagement(tid, mtype)
    snapshot = activity_service._resolve_snapshot_if_needed(None, tid, mtype)

    created = create_review_record(
        user_id=uid,
        tmdb_id=tid,
        media_type=mtype,
        title=cleaned["title"],
        body=cleaned["body"],
        contains_spoilers=cleaned["contains_spoilers"],
        verdict_id=cleaned.get("verdict_id"),
        movie_snapshot=snapshot,
    )

    try:
        record_activity_event(
            user_id=uid,
            tmdb_id=tid,
            media_type=mtype,
            event_type="reviewed",
            value={
                "review_id": created["id"],
                "contains_spoilers": created["contains_spoilers"],
                "verdict_id": created.get("verdict_id"),
            },
            occurred_at=created["created_at"],
        )
    except Exception:
        try:
            remove_review_record(created["id"])
        except Exception as exc:  # pragma: no cover - defensive fallback
            logger.error(
                "Compensating review removal failed after event error",
                extra={"error_type": type(exc).__name__},
            )
        raise

    _sync_taste_profile_after_review(uid, tid, mtype)
    if created.get("verdict_id"):
        try:
            from app.models.user_movie_state_model import upsert_user_movie_state

            upsert_user_movie_state(uid, tid, media_type=mtype, updates={"verdict_id": created["verdict_id"]})
        except Exception:
            pass
    try:
        from app.services import achievement_service, challenge_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
        challenge_service.evaluate_user_challenges(uid)
    except Exception:
        pass
    _enrich_reviews_metadata([created], viewer_oid=uid)
    return created


def update_review(
    user_id: Any,
    review_id: Any,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Update an active review after verifying ownership."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )

    existing = get_review_by_id(rid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    if existing["user_id"] != str(uid):
        raise AuthorizationError(
            message="You do not have permission to modify another user's review."
        )

    updates = _validate_review_payload(
        data,
        is_create=False,
        existing_verdict_id=existing.get("verdict_id"),
    )

    update_kwargs: dict[str, Any] = {}
    if "title" in updates:
        update_kwargs["title"] = updates["title"]
    if "body" in updates:
        update_kwargs["body"] = updates["body"]
    if "contains_spoilers" in updates:
        update_kwargs["contains_spoilers"] = updates["contains_spoilers"]
    if "verdict_id" in updates:
        update_kwargs["verdict_id"] = updates["verdict_id"]

    updated = update_review_record(rid, **update_kwargs)
    if "verdict_id" in update_kwargs:
        try:
            from app.models.user_movie_state_model import upsert_user_movie_state

            upsert_user_movie_state(
                uid,
                int(updated["tmdb_id"]),
                media_type=updated["media_type"],
                updates={"verdict_id": updated.get("verdict_id")},
            )
        except Exception:
            pass
    _sync_taste_profile_after_review(uid, int(updated["tmdb_id"]), updated["media_type"])
    _enrich_reviews_metadata([updated], viewer_oid=uid)
    return updated


def delete_review(user_id: Any, review_id: Any) -> dict[str, Any]:
    """Soft-delete an active review after verifying ownership (allowing replacement)."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )

    existing = get_review_by_id(rid, include_removed=False)
    if existing is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    if existing["user_id"] != str(uid):
        raise AuthorizationError(
            message="You do not have permission to delete another user's review."
        )

    removed = remove_review_record(rid)
    try:
        from app.models.user_movie_state_model import upsert_user_movie_state

        upsert_user_movie_state(
            uid,
            int(existing["tmdb_id"]),
            media_type=existing["media_type"],
            updates={"verdict_id": None},
        )
    except Exception:
        pass
    _sync_taste_profile_after_review(uid, int(existing["tmdb_id"]), existing["media_type"])
    return removed


def get_review(user_id: Any, review_id: Any) -> dict[str, Any]:
    """Fetch a single active review by ID while enforcing author privacy settings."""
    viewer_oid = (
        validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
        if user_id is not None
        else None
    )
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )

    review = get_review_by_id(rid, include_removed=False)
    if review is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")

    author_doc = ensure_review_accessible(review, viewer_oid)
    authors_map = {review["user_id"]: author_doc} if author_doc else {}
    _enrich_reviews_metadata([review], authors_map=authors_map, viewer_oid=viewer_oid)
    return review


def _parse_pagination_filters(
    filters: dict[str, Any] | None,
    *,
    allowed_keys: frozenset[str],
    default_limit: int = 20,
) -> tuple[int, int, int]:
    limit = default_limit
    skip = 0
    page = 1
    if filters is not None:
        if not isinstance(filters, dict):
            raise ValidationError(errors={"filters": "filters must be a dictionary."})
        check_no_nosql_operators(filters, path="filters")
        unexpected = sorted(set(filters.keys()) - allowed_keys)
        if unexpected:
            raise ValidationError(
                errors={key: "Unsupported filter parameter." for key in unexpected}
            )
        limit = int(
            validate_number_range(
                filters.get("limit", default_limit),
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
            page = (skip // limit) + 1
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
    return limit, skip, page


def list_media_reviews(
    tmdb_id: Any,
    media_type: Any = "movie",
    filters: dict[str, Any] | None = None,
    *,
    viewer_user_id: Any = None,
) -> dict[str, Any]:
    """List publicly visible active reviews for a movie or TV series with pagination."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    viewer_oid = (
        validate_object_id(
            str(viewer_user_id) if not isinstance(viewer_user_id, str) else viewer_user_id,
            "user_id",
        )
        if viewer_user_id is not None
        else None
    )

    limit, skip, _ = _parse_pagination_filters(
        filters,
        allowed_keys=_REVIEW_LIST_FILTER_KEYS,
        default_limit=20,
    )

    raw_batch = list_reviews(
        tmdb_id=tid,
        media_type=mtype,
        include_removed=False,
        limit=100,
        skip=0,
    )
    authors_map = fetch_authors_by_ids([item["user_id"] for item in raw_batch])
    visible_items = [
        item
        for item in raw_batch
        if is_review_visible_to_viewer(
            authors_map.get(item["user_id"]),
            item["user_id"],
            viewer_oid,
        )
    ]

    total_count = len(visible_items)
    page_items = visible_items[skip : skip + limit]
    _enrich_reviews_metadata(page_items, authors_map=authors_map, viewer_oid=viewer_oid)
    verdict_summary = get_media_verdict_summary(tid, mtype, viewer_user_id=viewer_oid)

    return {
        "items": page_items,
        "count": len(page_items),
        "total_count": total_count,
        "limit": limit,
        "skip": skip,
        "tmdb_id": tid,
        "media_type": mtype,
        "verdict_summary": verdict_summary,
    }


def list_user_reviews(
    target_user_id: Any,
    filters: dict[str, Any] | None = None,
    *,
    viewer_user_id: Any = None,
) -> dict[str, Any]:
    """List active reviews written by a specific user, enforcing profile/review privacy."""
    target_oid = validate_object_id(
        str(target_user_id) if not isinstance(target_user_id, str) else target_user_id,
        "user_id",
    )
    viewer_oid = (
        validate_object_id(
            str(viewer_user_id) if not isinstance(viewer_user_id, str) else viewer_user_id,
            "user_id",
        )
        if viewer_user_id is not None
        else None
    )

    authors_map = fetch_authors_by_ids([str(target_oid)])
    author_doc = authors_map.get(str(target_oid))
    if author_doc is None:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    if not is_review_visible_to_viewer(author_doc, str(target_oid), viewer_oid):
        raise AuthorizationError(
            message="This user's reviews are not publicly accessible due to privacy settings.",
            code="REVIEW_PRIVATE",
        )

    limit, skip, page = _parse_pagination_filters(
        filters,
        allowed_keys=_USER_REVIEW_LIST_FILTER_KEYS,
        default_limit=12,
    )

    media_type_filter = None
    search_filter = None
    if filters:
        if filters.get("media_type") is not None:
            media_type_filter = validate_media_type(filters["media_type"], "media_type")
        if filters.get("search") is not None:
            raw_search = filters["search"]
            if not isinstance(raw_search, str):
                raise ValidationError(errors={"search": "search must be a string."})
            search_filter = raw_search.strip() or None

    items = list_reviews(
        user_id=target_oid,
        media_type=media_type_filter,
        search=search_filter,
        include_removed=False,
        limit=limit,
        skip=skip,
    )
    total_count = count_reviews(
        user_id=target_oid,
        media_type=media_type_filter,
        search=search_filter,
        include_removed=False,
    )
    _enrich_reviews_metadata(items, authors_map=authors_map, viewer_oid=viewer_oid)

    return {
        "items": items,
        "count": len(items),
        "total_count": total_count,
        "limit": limit,
        "skip": skip,
        "page": page,
        "has_more": (skip + len(items)) < total_count,
        "user_id": str(target_oid),
    }


def list_active_verdicts() -> list[dict[str, Any]]:
    """Return active backend-configured verdicts sorted by display_order."""
    return list_verdicts(include_inactive=False)


def like_review(user_id: Any, review_id: Any) -> dict[str, Any]:
    """Like an accessible active review without duplicate likes."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )

    review = get_review_by_id(rid, include_removed=False)
    if review is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    ensure_review_accessible(review, uid)

    result = like_review_record(rid, uid)
    from app.services import notification_service

    snap = review.get("movie_snapshot") or {}
    title_label = snap.get("title") or "your review"
    notification_service.create_notification(
        recipient_id=review["user_id"],
        sender_id=uid,
        notification_type="review_liked",
        related_resource_id=str(rid),
        related_resource_type="review",
        message=f"Someone liked your review of {title_label}.",
        metadata={"tmdb_id": review.get("tmdb_id"), "media_type": review.get("media_type")},
    )
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(review["user_id"], categories={"social"})
    except Exception:
        pass
    return result


def unlike_review(user_id: Any, review_id: Any) -> dict[str, Any]:
    """Idempotently unlike an accessible active review."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    rid = validate_object_id(
        str(review_id) if not isinstance(review_id, str) else review_id,
        "review_id",
    )

    review = get_review_by_id(rid, include_removed=False)
    if review is None:
        raise NotFoundError(message="Active review not found.", code="REVIEW_NOT_FOUND")
    ensure_review_accessible(review, uid)

    return unlike_review_record(rid, uid)


COMMUNITY_VERDICT_CATEGORIES: tuple[dict[str, str], ...] = (
    {"verdict_id": "masterpiece", "label": "Masterpiece", "emoji": "\U0001F3C6", "color": "#eab308"},
    {"verdict_id": "worth_it", "label": "Worth Watching", "emoji": "\U0001F37F", "color": "#10b981"},
    {"verdict_id": "one_time_watch", "label": "One-Time Watch", "emoji": "\U0001F44D", "color": "#3b82f6"},
    {"verdict_id": "skip", "label": "Skip", "emoji": "\u23ED\uFE0F", "color": "#ef4444"},
)
_CANONICAL_VERDICT_IDS: frozenset[str] = frozenset(c["verdict_id"] for c in COMMUNITY_VERDICT_CATEGORIES)


def _largest_remainder_percentages(counts: dict[str, int], total: int) -> dict[str, int]:
    if total <= 0:
        return {cid: 0 for cid in _CANONICAL_VERDICT_IDS}
    exact = {
        c["verdict_id"]: (counts.get(c["verdict_id"], 0) * 100.0) / total
        for c in COMMUNITY_VERDICT_CATEGORIES
    }
    floored = {k: int(v) for k, v in exact.items()}
    remainder = 100 - sum(floored.values())
    if remainder > 0:
        ranked = sorted(
            COMMUNITY_VERDICT_CATEGORIES,
            key=lambda c: (-(exact[c["verdict_id"]] - floored[c["verdict_id"]]), -counts.get(c["verdict_id"], 0)),
        )
        for item in ranked[:remainder]:
            floored[item["verdict_id"]] += 1
    return floored


def get_media_verdict_summary(
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    viewer_user_id: Any = None,
) -> dict[str, Any]:
    """Aggregate backend-authoritative Community Verdict counts & percentages for a movie or TV show."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    viewer_oid = (
        validate_object_id(str(viewer_user_id) if not isinstance(viewer_user_id, str) else viewer_user_id, "user_id")
        if viewer_user_id is not None
        else None
    )

    from bson import ObjectId
    from app.extensions import mongo
    from app.models.block_model import list_blocked_user_ids
    from app.models.review_model import REVIEWS_COLLECTION
    from app.models.user_model import USER_COLLECTION
    from app.models.user_movie_state_model import USER_MOVIE_STATES_COLLECTION

    db = mongo.get_db()
    blocked_ids: set[str] = (
        {str(oid) for oid in list_blocked_user_ids(viewer_oid)} if viewer_oid is not None else set()
    )

    votes_by_user: dict[str, str] = {}

    # 1. Standalone verdict votes on user_movie_states
    for doc in db[USER_MOVIE_STATES_COLLECTION].find(
        {"tmdb_id": tid, "media_type": mtype, "verdict_id": {"$in": list(_CANONICAL_VERDICT_IDS)}},
        {"user_id": 1, "verdict_id": 1},
    ):
        uid_str = str(doc.get("user_id") or "")
        vid = str(doc.get("verdict_id") or "").strip().lower()
        if uid_str and vid in _CANONICAL_VERDICT_IDS:
            votes_by_user[uid_str] = vid

    # 2. Active reviews take precedence per user_id
    for doc in db[REVIEWS_COLLECTION].find(
        {
            "tmdb_id": tid,
            "media_type": mtype,
            "status": "active",
            "verdict_id": {"$in": list(_CANONICAL_VERDICT_IDS)},
        },
        {"user_id": 1, "verdict_id": 1},
    ):
        uid_str = str(doc.get("user_id") or "")
        vid = str(doc.get("verdict_id") or "").strip().lower()
        if uid_str and vid in _CANONICAL_VERDICT_IDS:
            votes_by_user[uid_str] = vid

    # Exclude blocked users and inactive/suspended users
    candidate_oids = [ObjectId(uid_str) for uid_str in votes_by_user if uid_str not in blocked_ids]
    active_ids: set[str] = set()
    if candidate_oids:
        for u in db[USER_COLLECTION].find(
            {"_id": {"$in": candidate_oids}, "account_status": "active"},
            {"_id": 1},
        ):
            active_ids.add(str(u["_id"]))

    counts = {c["verdict_id"]: 0 for c in COMMUNITY_VERDICT_CATEGORIES}
    for uid_str, vid in votes_by_user.items():
        if uid_str in active_ids:
            counts[vid] += 1

    total_votes = sum(counts.values())
    percentages = _largest_remainder_percentages(counts, total_votes)

    categories = [
        {
            "verdict_id": c["verdict_id"],
            "label": c["label"],
            "emoji": c["emoji"],
            "color": c["color"],
            "count": counts[c["verdict_id"]],
            "percentage": percentages[c["verdict_id"]],
        }
        for c in COMMUNITY_VERDICT_CATEGORIES
    ]

    leading_cat = None
    if total_votes > 0:
        leading_cat = max(categories, key=lambda item: item["count"])

    viewer_str = str(viewer_oid) if viewer_oid is not None else None
    user_verdict_id = votes_by_user.get(viewer_str) if viewer_str and viewer_str in active_ids else None

    return {
        "tmdb_id": tid,
        "media_type": mtype,
        "total_votes": total_votes,
        "leading_verdict": (
            {
                "verdict_id": leading_cat["verdict_id"],
                "label": leading_cat["label"],
                "emoji": leading_cat["emoji"],
                "color": leading_cat["color"],
                "count": leading_cat["count"],
                "percentage": leading_cat["percentage"],
            }
            if leading_cat
            else None
        ),
        "leading_percentage": leading_cat["percentage"] if leading_cat else 0,
        "user_verdict_id": user_verdict_id,
        "categories": categories,
    }


def set_media_verdict(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
    verdict_id: Any = None,
) -> dict[str, Any]:
    """Submit or change the user's Community Verdict vote for a released movie or TV show."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    cleaned_vid = validate_verdict_id(verdict_id, "verdict_id")
    if cleaned_vid not in _CANONICAL_VERDICT_IDS:
        raise ValidationError(
            message="Unsupported Community Verdict category.",
            errors={"verdict_id": "Must be masterpiece, worth_it, one_time_watch, or skip."},
        )

    activity_service.ensure_title_released_for_engagement(tid, mtype)

    from app.models.user_movie_state_model import upsert_user_movie_state

    upsert_user_movie_state(uid, tid, media_type=mtype, updates={"verdict_id": cleaned_vid})

    existing_review = get_active_user_review(uid, tid, mtype)
    if existing_review is not None:
        update_review_record(existing_review["id"], verdict_id=cleaned_vid)

    _sync_taste_profile_after_review(uid, tid, mtype)
    return get_media_verdict_summary(tid, mtype, viewer_user_id=uid)


def clear_media_verdict(
    user_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Remove the user's Community Verdict vote for a movie or TV show."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")

    from app.models.user_movie_state_model import upsert_user_movie_state

    upsert_user_movie_state(uid, tid, media_type=mtype, updates={"verdict_id": None})

    existing_review = get_active_user_review(uid, tid, mtype)
    if existing_review is not None:
        update_review_record(existing_review["id"], verdict_id=None)

    _sync_taste_profile_after_review(uid, tid, mtype)
    return get_media_verdict_summary(tid, mtype, viewer_user_id=uid)
