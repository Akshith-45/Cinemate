"""User management, profile updates, and ownership-safe query services."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.datastructures import FileStorage

from app.extensions import mongo
from app.models import (
    USER_COLLECTION,
    build_new_user_document,
    ensure_user_indexes,
    serialize_user,
    utc_now,
)
from app.services.cloudinary_service import delete_profile_image, upload_profile_image
from app.utils.errors import AuthenticationError, ConflictError, NotFoundError, ValidationError
from app.utils.validators import (
    validate_bio,
    validate_country_code,
    validate_display_name,
    validate_image_upload,
    validate_language_code,
    validate_object_id,
    validate_privacy_settings,
    validate_username,
)

logger = logging.getLogger(__name__)


def get_user_by_id(user_id: ObjectId | str) -> dict[str, Any]:
    """Fetch a user document by ObjectId or raise NotFoundError."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    db = mongo.get_db()
    doc = db[USER_COLLECTION].find_one({"_id": oid})
    if not doc:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    return doc


def upsert_google_user(verified_claims: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Find or safely create/link a user from verified Google ID token claims."""
    db = mongo.get_db()
    ensure_user_indexes(db)
    users = db[USER_COLLECTION]

    google_id = verified_claims["google_id"]
    email = verified_claims["email"]
    now = utc_now()

    existing_by_google = users.find_one({"google_id": google_id})
    if existing_by_google:
        if existing_by_google.get("account_status") != "active":
            raise AuthenticationError(
                message="This account is currently inactive.",
                code="ACCOUNT_INACTIVE",
            )

        updates: dict[str, Any] = {
            "email_verified": True,
            "updated_at": now,
        }
        if (
            existing_by_google.get("profile_picture_source") != "cloudinary"
            and verified_claims.get("picture")
        ):
            updates["profile_picture_url"] = verified_claims["picture"]
            updates["profile_picture_source"] = "google"

        updated = users.find_one_and_update(
            {"_id": existing_by_google["_id"]},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
        return updated or existing_by_google, False

    existing_by_email = users.find_one({"email": email})
    if existing_by_email:
        bound_google_id = existing_by_email.get("google_id")
        if bound_google_id and bound_google_id != google_id:
            logger.warning(
                "Security event: blocked conflicting Google account link attempt",
                extra={"existing_user_id": str(existing_by_email["_id"])},
            )
            raise ConflictError(
                message="An account with this email is already linked to another Google identity.",
                code="ACCOUNT_CONFLICT",
            )

        if existing_by_email.get("account_status") != "active":
            raise AuthenticationError(
                message="This account is currently inactive.",
                code="ACCOUNT_INACTIVE",
            )

        linked = users.find_one_and_update(
            {"_id": existing_by_email["_id"]},
            {
                "$set": {
                    "google_id": google_id,
                    "email_verified": True,
                    "updated_at": now,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        logger.info(
            "Safely linked Google identity to existing verified email user",
            extra={"user_id": str(existing_by_email["_id"])},
        )
        return linked or existing_by_email, False

    display_name = validate_display_name(
        verified_claims.get("name") or email.split("@")[0]
    )
    new_doc = build_new_user_document(
        google_id=google_id,
        email=email,
        email_verified=verified_claims["email_verified"],
        display_name=display_name,
        profile_picture_url=verified_claims.get("picture", ""),
    )

    try:
        insert_res = users.insert_one(new_doc)
    except DuplicateKeyError as exc:
        logger.warning("Duplicate user creation prevented by MongoDB unique index")
        raise ConflictError(
            message="An account with this identity already exists.",
            code="DUPLICATE_ACCOUNT",
        ) from exc

    new_doc["_id"] = insert_res.inserted_id
    return new_doc, True


def is_username_available(username: str, *, exclude_user_id: ObjectId | None = None) -> dict[str, Any]:
    """Validate username format and check case-insensitive availability."""
    cleaned = validate_username(username)
    db = mongo.get_db()
    ensure_user_indexes(db)

    query: dict[str, Any] = {"username_lower": cleaned.lower()}
    if exclude_user_id is not None:
        query["_id"] = {"$ne": exclude_user_id}

    taken = db[USER_COLLECTION].find_one(query, {"_id": 1}) is not None
    return {
        "username": cleaned,
        "available": not taken,
    }


def update_username(user_id: ObjectId | str, username: Any) -> dict[str, Any]:
    """Validate and update a user's unique case-insensitive username."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    cleaned = validate_username(username)

    db = mongo.get_db()
    ensure_user_indexes(db)

    conflict = db[USER_COLLECTION].find_one(
        {"username_lower": cleaned.lower(), "_id": {"$ne": oid}},
        {"_id": 1},
    )
    if conflict:
        raise ConflictError(
            message="Validation failed",
            code="USERNAME_TAKEN",
            errors={"username": "Username already exists"},
        )

    try:
        updated = db[USER_COLLECTION].find_one_and_update(
            {"_id": oid},
            {
                "$set": {
                    "username": cleaned,
                    "username_lower": cleaned.lower(),
                    "onboarding_completed": True,
                    "updated_at": utc_now(),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="Validation failed",
            code="USERNAME_TAKEN",
            errors={"username": "Username already exists"},
        ) from exc

    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    return serialize_user(updated, include_private=True)


def update_profile(user_id: ObjectId | str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and update editable profile fields (and optional onboarding username)."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    db = mongo.get_db()
    ensure_user_indexes(db)

    updates: dict[str, Any] = {}
    errors: dict[str, str] = {}

    if "display_name" in payload:
        try:
            updates["display_name"] = validate_display_name(payload["display_name"])
        except ValidationError as exc:
            errors.update(exc.errors or {"display_name": exc.message})

    if "bio" in payload:
        try:
            updates["bio"] = validate_bio(payload["bio"])
        except ValidationError as exc:
            errors.update(exc.errors or {"bio": exc.message})

    if "preferred_language" in payload:
        try:
            updates["preferred_language"] = validate_language_code(payload["preferred_language"])
        except ValidationError as exc:
            errors.update(exc.errors or {"preferred_language": exc.message})

    if "preferred_country" in payload:
        try:
            updates["preferred_country"] = validate_country_code(payload["preferred_country"])
        except ValidationError as exc:
            errors.update(exc.errors or {"preferred_country": exc.message})

    if "username" in payload:
        try:
            cleaned_username = validate_username(payload["username"])
            existing = db[USER_COLLECTION].find_one(
                {"username_lower": cleaned_username.lower(), "_id": {"$ne": oid}},
                {"_id": 1},
            )
            if existing:
                raise ConflictError(
                    message="Validation failed",
                    code="USERNAME_TAKEN",
                    errors={"username": "Username already exists"},
                )
            updates["username"] = cleaned_username
            updates["username_lower"] = cleaned_username.lower()
            updates["onboarding_completed"] = True
        except ValidationError as exc:
            errors.update(exc.errors or {"username": exc.message})

    if errors:
        raise ValidationError(message="Validation failed", errors=errors)

    if not updates:
        raise ValidationError(
            message="Validation failed",
            errors={"profile": "Provide at least one profile field to update."},
        )

    updates["updated_at"] = utc_now()

    try:
        updated = db[USER_COLLECTION].find_one_and_update(
            {"_id": oid},
            {"$set": updates},
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="Validation failed",
            code="USERNAME_TAKEN",
            errors={"username": "Username already exists"},
        ) from exc

    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    return serialize_user(updated, include_private=True)


def update_privacy(user_id: ObjectId | str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and update a user's privacy settings."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    cleaned = validate_privacy_settings(payload)

    db = mongo.get_db()
    user_doc = get_user_by_id(oid)
    merged_privacy = {
        **(user_doc.get("privacy_settings") or {}),
        **cleaned,
    }

    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": oid},
        {
            "$set": {
                "privacy_settings": merged_privacy,
                "updated_at": utc_now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    if merged_privacy.get("profile_visibility") == "public":
        try:
            from app.models import auto_accept_pending_requests_for_target

            auto_accept_pending_requests_for_target(oid)
        except Exception:
            pass
    return serialize_user(updated, include_private=True)


def update_profile_picture(
    user_id: ObjectId | str,
    file_storage: FileStorage | None,
    *,
    max_bytes: int,
) -> dict[str, Any]:
    """Validate image bytes, upload to Cloudinary, and persist profile_picture_url."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    raw_bytes, _, _ = validate_image_upload(file_storage, max_bytes=max_bytes)

    user_doc = get_user_by_id(oid)
    old_public_id = user_doc.get("profile_picture_public_id")

    upload_result = upload_profile_image(raw_bytes, user_id=str(oid))
    if old_public_id and old_public_id != upload_result["public_id"]:
        delete_profile_image(old_public_id)

    db = mongo.get_db()
    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": oid},
        {
            "$set": {
                "profile_picture_url": upload_result["secure_url"],
                "profile_picture_public_id": upload_result["public_id"],
                "profile_picture_source": "cloudinary",
                "updated_at": utc_now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    return serialize_user(updated, include_private=True)


def delete_profile_picture(user_id: ObjectId | str) -> dict[str, Any]:
    """Delete the user's Cloudinary profile picture (if any) and clear profile_picture_url."""
    oid = user_id if isinstance(user_id, ObjectId) else validate_object_id(user_id, "user_id")
    user_doc = get_user_by_id(oid)

    public_id = user_doc.get("profile_picture_public_id")
    if public_id:
        delete_profile_image(public_id)

    db = mongo.get_db()
    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": oid},
        {
            "$set": {
                "profile_picture_url": "",
                "profile_picture_public_id": None,
                "profile_picture_source": "none",
                "updated_at": utc_now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    return serialize_user(updated, include_private=True)
