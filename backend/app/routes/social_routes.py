"""Social networking routes: follow/unfollow, user search, friend suggestions, and user collections."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth, require_auth
from app.services import collection_service, social_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response

social_bp = Blueprint("social", __name__, url_prefix="/api/users")


@social_bp.get("/search")
@require_auth
@rate_limit("users_search", default_max=45, default_window=60)
def search_users():
    """GET /api/users/search - Search active CineMate users by username or display name."""
    data = social_service.search_users(
        g.current_user_id,
        query=request.args.get("q", ""),
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 12),
    )
    return success_response(
        data=data,
        message="Users retrieved.",
        status_code=200,
    )


@social_bp.get("/suggestions")
@require_auth
@rate_limit("users_suggestions", default_max=30, default_window=60)
def get_friend_suggestions():
    """GET /api/users/suggestions - Recommend users with similar movie tastes."""
    data = social_service.get_suggested_friends(
        g.current_user_id,
        limit=request.args.get("limit", 12),
    )
    return success_response(
        data=data,
        message="Friend suggestions retrieved.",
        status_code=200,
    )


@social_bp.post("/<target_user_id>/follow")
@require_auth
@rate_limit("users_follow", default_max=40, default_window=60)
def follow_user(target_user_id: str):
    """POST /api/users/<target_user_id>/follow - Follow another user."""
    data = social_service.follow_user(g.current_user_id, target_user_id)
    return success_response(
        data=data,
        message="User followed.",
        status_code=201,
    )


@social_bp.delete("/<target_user_id>/follow")
@require_auth
@rate_limit("users_follow", default_max=40, default_window=60)
def unfollow_user(target_user_id: str):
    """DELETE /api/users/<target_user_id>/follow - Unfollow a user."""
    data = social_service.unfollow_user(g.current_user_id, target_user_id)
    return success_response(
        data=data,
        message="User unfollowed.",
        status_code=200,
    )


@social_bp.get("/<target_user_id>/followers")
@require_auth
@rate_limit("users_follow_list", default_max=45, default_window=60)
def list_user_followers(target_user_id: str):
    """GET /api/users/<target_user_id>/followers - Paginated followers list."""
    data = social_service.list_followers(
        target_user_id,
        viewer_id=g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(
        data=data,
        message="Followers retrieved.",
        status_code=200,
    )


@social_bp.get("/<target_user_id>/following")
@require_auth
@rate_limit("users_follow_list", default_max=45, default_window=60)
def list_user_following(target_user_id: str):
    """GET /api/users/<target_user_id>/following - Paginated following list."""
    data = social_service.list_following(
        target_user_id,
        viewer_id=g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(
        data=data,
        message="Following list retrieved.",
        status_code=200,
    )


@social_bp.get("/<target_user_id>/collections")
@optional_auth
@rate_limit("users_collections_list", default_max=60, default_window=60)
def list_user_collections(target_user_id: str):
    """GET /api/users/<target_user_id>/collections - List a user's collections respecting privacy."""
    viewer_id = getattr(g, "current_user_id", None)
    data = collection_service.list_user_collections(
        target_user_id,
        viewer_user_id=viewer_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(
        data=data,
        message="User collections retrieved.",
        status_code=200,
    )
