"""Authenticated user profile, username, privacy, and picture API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware import ensure_ownership, require_auth
from app.models import count_follow_stats, count_reviews, is_following_user, serialize_user
from app.services.review_service import is_review_visible_to_viewer
from app.services.user_service import (
    delete_profile_picture,
    get_user_by_id,
    is_username_available,
    update_privacy,
    update_profile,
    update_profile_picture,
    update_username,
)
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

user_bp = Blueprint("users", __name__, url_prefix="/api/users")


def _attach_profile_stats(user_payload: dict, user_doc: dict, *, include_reviews_count: bool) -> dict:
    reviews_count = count_reviews(user_id=user_doc["_id"], include_removed=False) if include_reviews_count else None
    follow_counts = count_follow_stats(user_doc["_id"])
    user_payload["stats"] = {
        "reviews_count": reviews_count,
        "followers_count": follow_counts["followers_count"],
        "following_count": follow_counts["following_count"],
    }
    return user_payload


@user_bp.get("/profile")
@require_auth
def get_own_profile():
    """GET /api/users/profile - Retrieve the authenticated user's profile."""
    payload = serialize_user(g.current_user, include_private=True)
    _attach_profile_stats(payload, g.current_user, include_reviews_count=True)
    return success_response(
        data={"user": payload},
        message="User profile retrieved.",
        status_code=200,
    )


@user_bp.put("/profile")
@require_auth
def update_own_profile():
    """PUT /api/users/profile - Update authenticated user's editable profile fields."""
    payload = validate_json_body(
        request,
        allowed_fields={
            "display_name",
            "bio",
            "preferred_language",
            "preferred_country",
            "username",
        },
    )
    updated_user = update_profile(g.current_user_id, payload)
    return success_response(
        data={"user": updated_user},
        message="Profile updated successfully.",
        status_code=200,
    )


@user_bp.patch("/username")
@require_auth
def patch_own_username():
    """PATCH /api/users/username - Set or update unique case-insensitive username."""
    payload = validate_json_body(
        request,
        required_fields={"username"},
        allowed_fields={"username"},
    )
    updated_user = update_username(g.current_user_id, payload["username"])
    return success_response(
        data={"user": updated_user},
        message="Username updated successfully.",
        status_code=200,
    )


@user_bp.get("/username-available")
@require_auth
@rate_limit(
    "username_check",
    max_requests_config="USERNAME_CHECK_RATE_LIMIT_MAX",
    window_config="USERNAME_CHECK_RATE_LIMIT_WINDOW_SECONDS",
    default_max=30,
    default_window=60,
)
def check_username_availability():
    """GET /api/users/username-available?username=... - Check username rules and uniqueness."""
    username = request.args.get("username", "")
    if not username:
        raise ValidationError(
            message="Validation failed",
            errors={"username": "username query parameter is required."},
        )
    result = is_username_available(username, exclude_user_id=g.current_user["_id"])
    return success_response(
        data=result,
        message="Username availability checked.",
        status_code=200,
    )


@user_bp.patch("/privacy")
@require_auth
def patch_own_privacy():
    """PATCH /api/users/privacy - Update authenticated user's privacy settings."""
    payload = validate_json_body(
        request,
        allowed_fields={
            "profile_visibility",
            "show_watchlist",
            "show_reviews",
            "show_gist",
            "allow_recommendations",
        },
    )
    updated_user = update_privacy(g.current_user_id, payload)
    return success_response(
        data={"user": updated_user},
        message="Privacy settings updated.",
        status_code=200,
    )


@user_bp.post("/profile-picture")
@require_auth
@rate_limit("profile_picture_upload")
def upload_own_profile_picture():
    """POST /api/users/profile-picture - Validate and upload profile image to Cloudinary."""
    file_storage = request.files.get("image") or request.files.get("file")
    max_bytes = int(current_app.config.get("MAX_PROFILE_IMAGE_BYTES", 5 * 1024 * 1024))
    updated_user = update_profile_picture(
        g.current_user_id,
        file_storage,
        max_bytes=max_bytes,
    )
    return success_response(
        data={"user": updated_user},
        message="Profile picture updated.",
        status_code=200,
    )


@user_bp.delete("/profile-picture")
@require_auth
def remove_own_profile_picture():
    """DELETE /api/users/profile-picture - Remove the user's profile picture."""
    updated_user = delete_profile_picture(g.current_user_id)
    return success_response(
        data={"user": updated_user},
        message="Profile picture removed.",
        status_code=200,
    )


@user_bp.get("/<user_id>")
@require_auth
def get_user_profile_by_id(user_id: str):
    """GET /api/users/<user_id> - Retrieve a user's privacy-filtered public profile."""
    target_doc = get_user_by_id(user_id)
    is_owner = str(target_doc["_id"]) == g.current_user_id
    if not is_owner:
        from app.models.block_model import is_blocked_between
        from app.utils.errors import NotFoundError

        if is_blocked_between(g.current_user_id, target_doc["_id"]):
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    is_following = False if is_owner else is_following_user(g.current_user_id, target_doc["_id"])
    payload = serialize_user(target_doc, include_private=is_owner, viewer_follows=is_following)
    can_view_reviews = is_review_visible_to_viewer(
        target_doc, str(target_doc["_id"]), g.current_user_id
    )
    visibility = str(
        (target_doc.get("privacy_settings") or {}).get("profile_visibility", "public")
    )
    if is_owner or visibility == "public" or is_following:
        _attach_profile_stats(payload, target_doc, include_reviews_count=can_view_reviews)
    if not is_owner:
        from app.models import get_follow_request_status

        req_pending = False if is_following else get_follow_request_status(g.current_user_id, target_doc["_id"]) == "pending"
        payload["is_following"] = is_following
        payload["request_pending"] = req_pending
        payload["follow_status"] = "following" if is_following else ("requested" if req_pending else "none")
    return success_response(
        data={"user": payload},
        message="User profile retrieved.",
        status_code=200,
    )


@user_bp.put("/<user_id>/profile")
@require_auth
def update_user_profile_by_id(user_id: str):
    """PUT /api/users/<user_id>/profile - Ownership-enforced profile update endpoint."""
    ensure_ownership(user_id, allow_admin=False)
    payload = validate_json_body(
        request,
        allowed_fields={
            "display_name",
            "bio",
            "preferred_language",
            "preferred_country",
            "username",
        },
    )
    updated_user = update_profile(user_id, payload)
    return success_response(
        data={"user": updated_user},
        message="Profile updated successfully.",
        status_code=200,
    )
