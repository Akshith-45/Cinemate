"""Authenticated notification and social activity feed API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth
from app.services import feed_service, notification_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response

notification_bp = Blueprint("notifications", __name__, url_prefix="/api")


@notification_bp.get("/feed")
@require_auth
@rate_limit("social_feed", default_max=60, default_window=60)
def get_activity_feed():
    """GET /api/feed - Return paginated social activity feed from followed users."""
    data = feed_service.get_social_feed(
        g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Activity feed retrieved.", status_code=200)


@notification_bp.get("/notifications")
@require_auth
@rate_limit("notifications_list", default_max=60, default_window=60)
def list_my_notifications():
    """GET /api/notifications - List authenticated user's persistent notifications."""
    data = notification_service.list_notifications(
        g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Notifications retrieved.", status_code=200)


@notification_bp.get("/notifications/unread-count")
@require_auth
@rate_limit("notifications_count", default_max=120, default_window=60)
def get_my_unread_count():
    """GET /api/notifications/unread-count - Return unread notification count."""
    unread_count = notification_service.get_unread_count(g.current_user_id)
    return success_response(
        data={"unread_count": unread_count},
        message="Unread notification count retrieved.",
        status_code=200,
    )


@notification_bp.patch("/notifications/<notification_id>/read")
@require_auth
@rate_limit("notifications_write", default_max=60, default_window=60)
def mark_notification_read(notification_id: str):
    """PATCH /api/notifications/<notification_id>/read - Mark one notification read."""
    data = notification_service.mark_read(g.current_user_id, notification_id)
    return success_response(data=data, message="Notification marked as read.", status_code=200)


@notification_bp.post("/notifications/read-all")
@require_auth
@rate_limit("notifications_write", default_max=30, default_window=60)
def mark_all_notifications_read():
    """POST /api/notifications/read-all - Mark all unread notifications read."""
    data = notification_service.mark_all_read(g.current_user_id)
    return success_response(data=data, message="All notifications marked as read.", status_code=200)
