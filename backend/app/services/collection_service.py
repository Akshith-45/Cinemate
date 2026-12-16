"""Collection lifecycle, visibility enforcement, and item management service."""

from __future__ import annotations

import logging
import re
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    COLLECTIONS_COLLECTION,
    DEFAULT_PRIVACY_SETTINGS,
    USER_COLLECTION,
    add_item_to_collection_record,
    create_collection_record,
    delete_collection_record,
    ensure_collection_indexes,
    get_collection_by_ref,
    remove_item_from_collection_record,
    reorder_collection_items_record,
    serialize_collection,
    update_collection_record,
)
from app.services import activity_service
from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
from app.utils.errors import AppError, AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    sanitize_plain_text,
    validate_media_type,
    validate_movie_snapshot,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
    validate_tmdb_id,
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


def _is_owner_profile_private(owner_doc: dict[str, Any] | None) -> bool:
    if not owner_doc:
        return False
    if owner_doc.get("account_status", "active") != "active":
        return True
    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(owner_doc.get("privacy_settings") or {}),
    }
    return str(privacy.get("profile_visibility", "public")) == "private"


def _attach_owner_metadata(
    serialized_items: list[dict[str, Any]],
    *,
    viewer_user_id: str | None = None,
    authors_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if not serialized_items:
        return serialized_items
    if authors_map is None:
        authors_map = fetch_authors_by_ids([item["user_id"] for item in serialized_items])
    for item in serialized_items:
        owner_doc = authors_map.get(item["user_id"])
        item["owner"] = build_safe_author_summary(owner_doc)
        item["is_owner"] = viewer_user_id is not None and str(viewer_user_id) == item["user_id"]
    return serialized_items


def create_collection(user_id: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Create a new movie/TV collection for the authenticated user."""
    uid = _coerce_oid(user_id, "user_id")
    doc = create_collection_record(
        uid,
        title=data.get("title"),
        description=data.get("description", ""),
        cover_image_url=data.get("cover_image_url", ""),
        visibility=data.get("visibility", "public"),
    )
    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=str(uid))
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
    except Exception:
        pass
    return payload


def update_collection(user_id: Any, collection_id: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Update an owned collection's title, description, cover image, or visibility."""
    uid = _coerce_oid(user_id, "user_id")
    cid = _coerce_oid(collection_id, "collection_id")

    existing = get_collection_by_ref(str(cid))
    if not existing:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
    if str(existing["user_id"]) != str(uid):
        raise AuthorizationError(
            message="You do not have permission to edit this collection.",
            code="FORBIDDEN_COLLECTION_EDIT",
        )

    updates = {
        key: data[key]
        for key in ("title", "description", "cover_image_url", "visibility")
        if key in data
    }
    if not updates:
        raise ValidationError(
            message="Validation failed",
            errors={"collection": "Provide at least one field to update."},
        )

    doc = update_collection_record(cid, uid, updates)
    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=str(uid))
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
    except Exception:
        pass
    return payload


def delete_collection(user_id: Any, collection_id: Any) -> dict[str, Any]:
    """Delete an owned collection."""
    uid = _coerce_oid(user_id, "user_id")
    cid = _coerce_oid(collection_id, "collection_id")
    existing = get_collection_by_ref(str(cid))
    if not existing:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
    if str(existing["user_id"]) != str(uid):
        raise AuthorizationError(
            message="You do not have permission to delete this collection.",
            code="FORBIDDEN_COLLECTION_DELETE",
        )
    deleted = delete_collection_record(cid, uid)
    return {"deleted": deleted, "id": str(cid)}


def get_collection(collection_ref: str, *, viewer_user_id: str | None = None) -> dict[str, Any]:
    """Retrieve a collection by ID or share_slug, enforcing private visibility."""
    doc = get_collection_by_ref(collection_ref)
    if not doc:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")

    owner_id = str(doc["user_id"])
    is_owner = viewer_user_id is not None and str(viewer_user_id) == owner_id
    authors_map = fetch_authors_by_ids([owner_id])
    owner_doc = authors_map.get(owner_id)

    if not is_owner:
        if doc.get("visibility", "public") != "public" or _is_owner_profile_private(owner_doc):
            raise AuthorizationError(
                message="This collection is private.",
                code="FORBIDDEN_PRIVATE_COLLECTION",
            )

    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=viewer_user_id, authors_map=authors_map)
    return payload


def list_user_collections(
    target_user_id: Any,
    *,
    viewer_user_id: str | None = None,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List collections owned by target_user_id while respecting privacy."""
    target_oid = _coerce_oid(target_user_id, "user_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=50)
    is_owner = viewer_user_id is not None and str(viewer_user_id) == str(target_oid)

    try:
        db = mongo.get_db()
        ensure_collection_indexes(db)
        owner_doc = db[USER_COLLECTION].find_one({"_id": target_oid})
        if not owner_doc:
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
        if not is_owner and _is_owner_profile_private(owner_doc):
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )

        query: dict[str, Any] = {"user_id": target_oid}
        if not is_owner:
            query["visibility"] = "public"

        total = db[COLLECTIONS_COLLECTION].count_documents(query)
        skip = (clean_page - 1) * clean_limit
        cursor = (
            db[COLLECTIONS_COLLECTION]
            .find(query)
            .sort([("updated_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        items = [serialize_collection(doc) for doc in cursor]
        _attach_owner_metadata(
            items,
            viewer_user_id=viewer_user_id,
            authors_map={str(target_oid): owner_doc},
        )
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except (NotFoundError, AuthorizationError, ValidationError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to list user collections", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load user collections.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def browse_public_collections(
    *,
    search: Any = "",
    page: Any = 1,
    limit: Any = 12,
    viewer_user_id: str | None = None,
) -> dict[str, Any]:
    """Browse and search public collections from active non-private users."""
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=40)
    clean_search = ""
    if isinstance(search, str):
        clean_search = sanitize_plain_text(search).strip()[:100]

    try:
        db = mongo.get_db()
        ensure_collection_indexes(db)

        # Exclude collections owned by private or inactive accounts
        private_user_ids = [
            doc["_id"]
            for doc in db[USER_COLLECTION].find(
                {
                    "$or": [
                        {"account_status": {"$ne": "active"}},
                        {"privacy_settings.profile_visibility": "private"},
                    ]
                },
                {"_id": 1},
            )
        ]

        query: dict[str, Any] = {"visibility": "public"}
        if private_user_ids:
            query["user_id"] = {"$nin": private_user_ids}

        if clean_search:
            escaped = re.escape(clean_search)
            query["$or"] = [
                {"title": {"$regex": escaped, "$options": "i"}},
                {"description": {"$regex": escaped, "$options": "i"}},
            ]

        total = db[COLLECTIONS_COLLECTION].count_documents(query)
        skip = (clean_page - 1) * clean_limit
        cursor = (
            db[COLLECTIONS_COLLECTION]
            .find(query)
            .sort([("updated_at", DESCENDING), ("_id", DESCENDING)])
            .skip(skip)
            .limit(clean_limit)
        )
        items = [serialize_collection(doc) for doc in cursor]
        _attach_owner_metadata(items, viewer_user_id=viewer_user_id)
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": items,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": clean_page * clean_limit < total,
        }
    except ValidationError:
        raise
    except PyMongoError as exc:
        logger.warning("Failed to browse public collections", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to browse public collections.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def add_collection_item(user_id: Any, collection_id: Any, data: dict[str, Any]) -> dict[str, Any]:
    """Add a movie or TV show (including upcoming titles) to an owned collection."""
    uid = _coerce_oid(user_id, "user_id")
    cid = _coerce_oid(collection_id, "collection_id")

    existing = get_collection_by_ref(str(cid))
    if not existing:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
    if str(existing["user_id"]) != str(uid):
        raise AuthorizationError(
            message="You do not have permission to modify this collection.",
            code="FORBIDDEN_COLLECTION_EDIT",
        )

    tid = validate_tmdb_id(data.get("tmdb_id"), "tmdb_id")
    mtype = validate_media_type(data.get("media_type", "movie"), "media_type")
    note = data.get("note", "")

    snapshot_candidate: dict[str, Any] = {}
    for field in ("title", "release_year", "poster_path", "genre_ids"):
        if data.get(field) is not None:
            snapshot_candidate[field] = data[field]

    snapshot = validate_movie_snapshot(snapshot_candidate) if snapshot_candidate else {}
    if not snapshot or not snapshot.get("title"):
        resolved = activity_service._resolve_snapshot_if_needed(None, tid, mtype)
        if resolved:
            snapshot = {**resolved, **snapshot}

    doc = add_item_to_collection_record(
        cid,
        uid,
        tmdb_id=tid,
        media_type=mtype,
        snapshot=snapshot,
        note=note,
    )
    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=str(uid))
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
    except Exception:
        pass
    return payload


def remove_collection_item(
    user_id: Any,
    collection_id: Any,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Remove an item from an owned collection."""
    uid = _coerce_oid(user_id, "user_id")
    cid = _coerce_oid(collection_id, "collection_id")
    existing = get_collection_by_ref(str(cid))
    if not existing:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
    if str(existing["user_id"]) != str(uid):
        raise AuthorizationError(
            message="You do not have permission to modify this collection.",
            code="FORBIDDEN_COLLECTION_EDIT",
        )

    doc = remove_item_from_collection_record(
        cid,
        uid,
        tmdb_id=validate_tmdb_id(tmdb_id, "tmdb_id"),
        media_type=validate_media_type(media_type, "media_type"),
    )
    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=str(uid))
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
    except Exception:
        pass
    return payload


def reorder_collection_items(
    user_id: Any,
    collection_id: Any,
    raw_items: Any,
) -> dict[str, Any]:
    """Reorder items manually in an owned collection."""
    uid = _coerce_oid(user_id, "user_id")
    cid = _coerce_oid(collection_id, "collection_id")
    existing = get_collection_by_ref(str(cid))
    if not existing:
        raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
    if str(existing["user_id"]) != str(uid):
        raise AuthorizationError(
            message="You do not have permission to modify this collection.",
            code="FORBIDDEN_COLLECTION_EDIT",
        )

    if not isinstance(raw_items, list):
        raise ValidationError(
            message="Validation failed",
            errors={"items": "items must be an ordered list of {tmdb_id, media_type}."},
        )

    ordered_keys: list[tuple[int, str]] = []
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            raise ValidationError(
                message="Validation failed",
                errors={"items": f"items[{idx}] must be an object."},
            )
        tid = validate_tmdb_id(entry.get("tmdb_id"), f"items[{idx}].tmdb_id")
        mtype = validate_media_type(entry.get("media_type", "movie"), f"items[{idx}].media_type")
        ordered_keys.append((tid, mtype))

    doc = reorder_collection_items_record(cid, uid, ordered_keys)
    payload = serialize_collection(doc)
    _attach_owner_metadata([payload], viewer_user_id=str(uid))
    try:
        from app.services import achievement_service

        achievement_service.evaluate_user_achievements(uid, categories={"social"})
    except Exception:
        pass
    return payload
