"""MongoDB collections model, indexes, and CRUD operations."""

from __future__ import annotations

import logging
import re
import secrets
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, ConflictError, NotFoundError, ValidationError
from app.utils.validators import (
    sanitize_plain_text,
    validate_media_type,
    validate_movie_snapshot,
    validate_object_id,
    validate_string_length,
    validate_tmdb_id,
)

logger = logging.getLogger(__name__)

COLLECTIONS_COLLECTION = "collections"
VALID_COLLECTION_VISIBILITIES: frozenset[str] = frozenset({"public", "private"})
_COVER_URL_RE = re.compile(r"^https://[^\s<>\"]+$")
_TMDB_POSTER_PATH_RE = re.compile(r"^/[A-Za-z0-9._-]+$")


def ensure_collection_indexes(db: Database[Any]) -> None:
    """Create query and uniqueness indexes on the collections collection (idempotent)."""
    db[COLLECTIONS_COLLECTION].create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("updated_at", DESCENDING)],
                name="idx_collections_user_updated",
            ),
            IndexModel(
                [("visibility", ASCENDING), ("updated_at", DESCENDING)],
                name="idx_collections_visibility_updated",
            ),
            IndexModel(
                [("share_slug", ASCENDING)],
                unique=True,
                name="uq_collections_share_slug",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("title_lower", ASCENDING)],
                name="idx_collections_user_title_lower",
            ),
        ]
    )


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def validate_collection_title(value: Any) -> str:
    return validate_string_length(
        value,
        field_name="title",
        min_len=2,
        max_len=100,
    )


def validate_collection_description(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(
            message="Validation failed",
            errors={"description": "description must be a string."},
        )
    cleaned = sanitize_plain_text(value)
    if len(cleaned) > 500:
        raise ValidationError(
            message="Validation failed",
            errors={"description": "description must be at most 500 characters."},
        )
    return cleaned


def validate_collection_visibility(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError(
            message="Validation failed",
            errors={"visibility": "visibility must be 'public' or 'private'."},
        )
    cleaned = value.strip().lower()
    if cleaned not in VALID_COLLECTION_VISIBILITIES:
        raise ValidationError(
            message="Validation failed",
            errors={"visibility": "visibility must be 'public' or 'private'."},
        )
    return cleaned


def validate_cover_image_url(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(
            message="Validation failed",
            errors={"cover_image_url": "cover_image_url must be a string."},
        )
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) > 500:
        raise ValidationError(
            message="Validation failed",
            errors={"cover_image_url": "cover_image_url is too long."},
        )
    if _COVER_URL_RE.match(cleaned) or _TMDB_POSTER_PATH_RE.match(cleaned):
        return cleaned
    raise ValidationError(
        message="Validation failed",
        errors={
            "cover_image_url": "cover_image_url must be an HTTPS URL or a valid TMDB image path."
        },
    )


def _serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    added_at = item.get("added_at")
    return {
        "tmdb_id": int(item["tmdb_id"]),
        "media_type": item["media_type"],
        "title": item.get("title", ""),
        "release_year": item.get("release_year"),
        "poster_path": item.get("poster_path"),
        "genre_ids": list(item.get("genre_ids") or []),
        "note": item.get("note", ""),
        "position": int(item.get("position", 0)),
        "added_at": added_at.isoformat() if hasattr(added_at, "isoformat") else added_at,
    }


def serialize_collection(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize a MongoDB collection document for safe JSON responses."""
    items = sorted(doc.get("items") or [], key=lambda it: int(it.get("position", 0)))
    created_at = doc.get("created_at")
    updated_at = doc.get("updated_at")
    return {
        "id": str(doc["_id"]),
        "user_id": str(doc["user_id"]),
        "title": doc.get("title", ""),
        "description": doc.get("description", ""),
        "cover_image_url": doc.get("cover_image_url", ""),
        "visibility": doc.get("visibility", "public"),
        "share_slug": doc.get("share_slug", ""),
        "items_count": len(items),
        "items": [_serialize_item(it) for it in items],
        "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else created_at,
        "updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
    }


def _generate_share_slug() -> str:
    return secrets.token_urlsafe(8).replace("-", "").replace("_", "")[:12].lower()


def create_collection_record(
    user_id: ObjectId | str,
    *,
    title: str,
    description: str = "",
    cover_image_url: str = "",
    visibility: str = "public",
) -> dict[str, Any]:
    """Insert a new collection document in MongoDB."""
    uid = _coerce_oid(user_id, "user_id")
    clean_title = validate_collection_title(title)
    clean_desc = validate_collection_description(description)
    clean_cover = validate_cover_image_url(cover_image_url)
    clean_vis = validate_collection_visibility(visibility)
    now = utc_now()

    try:
        db = mongo.get_db()
        ensure_collection_indexes(db)
        for _ in range(3):
            doc = {
                "user_id": uid,
                "title": clean_title,
                "title_lower": clean_title.lower(),
                "description": clean_desc,
                "cover_image_url": clean_cover,
                "visibility": clean_vis,
                "share_slug": _generate_share_slug(),
                "items": [],
                "items_count": 0,
                "created_at": now,
                "updated_at": now,
            }
            try:
                res = db[COLLECTIONS_COLLECTION].insert_one(doc)
                doc["_id"] = res.inserted_id
                return doc
            except DuplicateKeyError:
                continue
        raise ConflictError(message="Unable to allocate unique share link.", code="COLLECTION_SLUG_CONFLICT")
    except (ValidationError, ConflictError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to create collection", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to create collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def get_collection_by_ref(collection_ref: str) -> dict[str, Any] | None:
    """Retrieve a collection by ObjectId string or share_slug."""
    if not isinstance(collection_ref, str) or not collection_ref.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"collection_id": "collection identifier is required."},
        )
    ref = collection_ref.strip()
    try:
        db = mongo.get_db()
        if ObjectId.is_valid(ref):
            doc = db[COLLECTIONS_COLLECTION].find_one({"_id": ObjectId(ref)})
            if doc:
                return doc
        return db[COLLECTIONS_COLLECTION].find_one({"share_slug": ref.lower()})
    except PyMongoError as exc:
        logger.warning("Failed to fetch collection", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def update_collection_record(
    collection_id: ObjectId | str,
    user_id: ObjectId | str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update editable fields of an owned collection."""
    cid = _coerce_oid(collection_id, "collection_id")
    uid = _coerce_oid(user_id, "user_id")
    set_fields: dict[str, Any] = {"updated_at": utc_now()}

    if "title" in updates:
        clean_title = validate_collection_title(updates["title"])
        set_fields["title"] = clean_title
        set_fields["title_lower"] = clean_title.lower()
    if "description" in updates:
        set_fields["description"] = validate_collection_description(updates["description"])
    if "cover_image_url" in updates:
        set_fields["cover_image_url"] = validate_cover_image_url(updates["cover_image_url"])
    if "visibility" in updates:
        set_fields["visibility"] = validate_collection_visibility(updates["visibility"])

    try:
        db = mongo.get_db()
        doc = db[COLLECTIONS_COLLECTION].find_one_and_update(
            {"_id": cid, "user_id": uid},
            {"$set": set_fields},
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")
        return doc
    except (ValidationError, NotFoundError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to update collection", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to update collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def delete_collection_record(collection_id: ObjectId | str, user_id: ObjectId | str) -> bool:
    """Delete an owned collection."""
    cid = _coerce_oid(collection_id, "collection_id")
    uid = _coerce_oid(user_id, "user_id")
    try:
        db = mongo.get_db()
        res = db[COLLECTIONS_COLLECTION].delete_one({"_id": cid, "user_id": uid})
        return res.deleted_count > 0
    except PyMongoError as exc:
        logger.warning("Failed to delete collection", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to delete collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def add_item_to_collection_record(
    collection_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    tmdb_id: int,
    media_type: str,
    snapshot: dict[str, Any],
    note: str = "",
) -> dict[str, Any]:
    """Append a movie or TV show to an owned collection, preventing duplicates."""
    cid = _coerce_oid(collection_id, "collection_id")
    uid = _coerce_oid(user_id, "user_id")
    clean_tmdb_id = validate_tmdb_id(tmdb_id, "tmdb_id")
    clean_media_type = validate_media_type(media_type)
    clean_snap = validate_movie_snapshot(snapshot) if snapshot else {}
    clean_note = ""
    if note:
        if not isinstance(note, str):
            raise ValidationError(message="Validation failed", errors={"note": "note must be a string."})
        clean_note = sanitize_plain_text(note)[:240]

    try:
        db = mongo.get_db()
        existing = db[COLLECTIONS_COLLECTION].find_one({"_id": cid, "user_id": uid})
        if not existing:
            raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")

        items = list(existing.get("items") or [])
        if any(
            int(it.get("tmdb_id", 0)) == clean_tmdb_id and it.get("media_type") == clean_media_type
            for it in items
        ):
            raise ConflictError(
                message="This title is already in the collection.",
                code="DUPLICATE_COLLECTION_ITEM",
            )

        now = utc_now()
        new_item = {
            "tmdb_id": clean_tmdb_id,
            "media_type": clean_media_type,
            "title": clean_snap.get("title", ""),
            "release_year": clean_snap.get("release_year"),
            "poster_path": clean_snap.get("poster_path"),
            "genre_ids": list(clean_snap.get("genre_ids") or []),
            "note": clean_note,
            "position": len(items),
            "added_at": now,
        }
        items.append(new_item)

        updated = db[COLLECTIONS_COLLECTION].find_one_and_update(
            {"_id": cid, "user_id": uid},
            {"$set": {"items": items, "items_count": len(items), "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        return updated or existing
    except (ValidationError, NotFoundError, ConflictError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to add item to collection", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to add item to collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def remove_item_from_collection_record(
    collection_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    tmdb_id: int,
    media_type: str,
) -> dict[str, Any]:
    """Remove an item from an owned collection and re-index positions."""
    cid = _coerce_oid(collection_id, "collection_id")
    uid = _coerce_oid(user_id, "user_id")
    clean_tmdb_id = validate_tmdb_id(tmdb_id, "tmdb_id")
    clean_media_type = validate_media_type(media_type)

    try:
        db = mongo.get_db()
        existing = db[COLLECTIONS_COLLECTION].find_one({"_id": cid, "user_id": uid})
        if not existing:
            raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")

        old_items = sorted(existing.get("items") or [], key=lambda it: int(it.get("position", 0)))
        new_items = [
            it
            for it in old_items
            if not (int(it.get("tmdb_id", 0)) == clean_tmdb_id and it.get("media_type") == clean_media_type)
        ]
        if len(new_items) == len(old_items):
            raise NotFoundError(message="Item not found in collection.", code="COLLECTION_ITEM_NOT_FOUND")

        for idx, it in enumerate(new_items):
            it["position"] = idx

        now = utc_now()
        updated = db[COLLECTIONS_COLLECTION].find_one_and_update(
            {"_id": cid, "user_id": uid},
            {"$set": {"items": new_items, "items_count": len(new_items), "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        return updated or existing
    except (ValidationError, NotFoundError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to remove collection item", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to remove item from collection.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def reorder_collection_items_record(
    collection_id: ObjectId | str,
    user_id: ObjectId | str,
    ordered_keys: list[tuple[int, str]],
) -> dict[str, Any]:
    """Reorder items in an owned collection manually."""
    cid = _coerce_oid(collection_id, "collection_id")
    uid = _coerce_oid(user_id, "user_id")

    try:
        db = mongo.get_db()
        existing = db[COLLECTIONS_COLLECTION].find_one({"_id": cid, "user_id": uid})
        if not existing:
            raise NotFoundError(message="Collection not found.", code="COLLECTION_NOT_FOUND")

        current_items = list(existing.get("items") or [])
        item_map = {(int(it["tmdb_id"]), it["media_type"]): it for it in current_items}
        if len(ordered_keys) != len(current_items) or set(ordered_keys) != set(item_map.keys()):
            raise ValidationError(
                message="Validation failed",
                errors={"items": "ordered items must match the exact items currently in the collection."},
            )

        reordered: list[dict[str, Any]] = []
        for idx, key in enumerate(ordered_keys):
            entry = dict(item_map[key])
            entry["position"] = idx
            reordered.append(entry)

        now = utc_now()
        updated = db[COLLECTIONS_COLLECTION].find_one_and_update(
            {"_id": cid, "user_id": uid},
            {"$set": {"items": reordered, "items_count": len(reordered), "updated_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        return updated or existing
    except (ValidationError, NotFoundError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to reorder collection items", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to reorder collection items.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
