"""Admin management, overview analytics, user moderation, AI monitoring, and audit service (Phase 5.4)."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    CONTENT_REPORTS_COLLECTION,
    QUIZ_QUESTIONS_COLLECTION,
    QUIZ_ROOMS_COLLECTION,
    REVIEW_COMMENTS_COLLECTION,
    REVIEWS_COLLECTION,
    USER_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    list_admin_audit_logs,
    list_content_reports,
    record_admin_audit,
    resolve_content_report,
)
from app.models.collection_model import COLLECTIONS_COLLECTION
from app.models.gist_model import USER_GISTS_COLLECTION
from app.models.session_model import SESSION_COLLECTION
from app.models.user_model import utc_now
from app.services import ai_provider_service, quiz_question_service
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page, validate_tmdb_id

logger = logging.getLogger(__name__)

ACTIVE_USER_WINDOW_DAYS = 7


def _safe_admin_user_view(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize user for admin inspection without exposing secrets or private movie activity."""
    created_at = doc.get("created_at")
    updated_at = doc.get("updated_at")
    return {
        "id": str(doc["_id"]),
        "username": doc.get("username"),
        "display_name": doc.get("display_name", ""),
        "email": doc.get("email", ""),
        "role": doc.get("role", "user"),
        "account_status": doc.get("account_status", "active"),
        "suspension_reason": doc.get("suspension_reason", ""),
        "bio": doc.get("bio", ""),
        "profile_visibility": (doc.get("privacy_settings") or {}).get("profile_visibility", "public"),
        "onboarding_completed": bool(doc.get("onboarding_completed", False)),
        "created_at": created_at.isoformat() if hasattr(created_at, "isoformat") else None,
        "updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else None,
    }


def get_admin_overview() -> dict[str, Any]:
    """Aggregate platform-wide overview metrics for the /admin dashboard."""
    db = mongo.get_db()
    now = utc_now()
    active_since = now - timedelta(days=ACTIVE_USER_WINDOW_DAYS)

    total_users = db[USER_COLLECTION].count_documents({})
    suspended_users = db[USER_COLLECTION].count_documents({"account_status": "suspended"})
    active_users = len(
        db[ACTIVITY_EVENTS_COLLECTION].distinct("user_id", {"occurred_at": {"$gte": active_since}})
    )

    movie_activity = db[USER_MOVIE_STATES_COLLECTION].count_documents({"media_type": "movie"})
    tv_activity = db[USER_MOVIE_STATES_COLLECTION].count_documents({"media_type": "tv"})
    total_reviews = db[REVIEWS_COLLECTION].count_documents({"status": "active"})
    total_collections = db[COLLECTIONS_COLLECTION].count_documents({})

    total_gists = db[USER_GISTS_COLLECTION].count_documents({})
    ready_gists = db[USER_GISTS_COLLECTION].count_documents({"insufficient_activity": False})

    total_quiz_rooms = db[QUIZ_ROOMS_COLLECTION].count_documents({})
    completed_quiz_rooms = db[QUIZ_ROOMS_COLLECTION].count_documents({"status": "completed"})
    pending_questions = db[QUIZ_QUESTIONS_COLLECTION].count_documents({"status": "pending"})
    approved_questions = db[QUIZ_QUESTIONS_COLLECTION].count_documents({"status": "approved"})
    rejected_questions = db[QUIZ_QUESTIONS_COLLECTION].count_documents({"status": "rejected"})

    open_reports = db[CONTENT_REPORTS_COLLECTION].count_documents({"status": "open"})

    return {
        "users": {
            "total": total_users,
            "active_last_7_days": active_users,
            "active_window_days": ACTIVE_USER_WINDOW_DAYS,
            "suspended": suspended_users,
        },
        "activity": {
            "movie_states": movie_activity,
            "tv_states": tv_activity,
            "total_states": movie_activity + tv_activity,
            "reviews": total_reviews,
            "collections": total_collections,
        },
        "gist": {
            "total_stored": total_gists,
            "ready_count": ready_gists,
        },
        "quizzes": {
            "total_rooms": total_quiz_rooms,
            "completed_matches": completed_quiz_rooms,
            "pending_questions": pending_questions,
            "approved_questions": approved_questions,
            "rejected_questions": rejected_questions,
        },
        "moderation": {
            "open_reports": open_reports,
            "pending_questions": pending_questions,
        },
        "ai": ai_provider_service.get_ai_status_snapshot(),
    }


def list_users_for_admin(
    *,
    search: str = "",
    account_status: str = "",
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """Search and paginate user accounts for admin inspection."""
    clean_page = validate_pagination_page(page, max_page=1000)
    raw_limit = int(limit.strip()) if isinstance(limit, str) and limit.strip().isdigit() else limit
    clean_limit = int(validate_number_range(raw_limit, "limit", min_val=1, max_val=50, integer_only=True))

    query: dict[str, Any] = {}
    if account_status in {"active", "suspended", "deactivated"}:
        query["account_status"] = account_status
    cleaned_search = str(search or "").strip()[:80]
    if cleaned_search:
        escaped = re.escape(cleaned_search)
        query["$or"] = [
            {"username": {"$regex": escaped, "$options": "i"}},
            {"display_name": {"$regex": escaped, "$options": "i"}},
            {"email": {"$regex": escaped, "$options": "i"}},
        ]

    db = mongo.get_db()
    total = db[USER_COLLECTION].count_documents(query)
    skip = (clean_page - 1) * clean_limit
    docs = list(
        db[USER_COLLECTION]
        .find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(clean_limit)
    )
    return {
        "items": [_safe_admin_user_view(d) for d in docs],
        "page": clean_page,
        "limit": clean_limit,
        "total": total,
        "has_next": clean_page * clean_limit < total,
    }


def get_user_detail_for_admin(user_id: str) -> dict[str, Any]:
    """Return safe user details and moderation audit history for an account."""
    oid = ObjectId(validate_object_id(user_id, "user_id"))
    db = mongo.get_db()
    doc = db[USER_COLLECTION].find_one({"_id": oid})
    if not doc:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    history = list_admin_audit_logs(target_id=str(oid), page=1, limit=25)
    return {
        "user": _safe_admin_user_view(doc),
        "moderation_history": history["items"],
    }


def suspend_user_account(
    *,
    admin_user: dict[str, Any],
    target_user_id: str,
    reason: str,
    confirm: bool,
) -> dict[str, Any]:
    """Suspend a non-admin user account, revoke active sessions, and record an audit log."""
    if not confirm:
        raise ValidationError(
            message="Explicit confirmation is required to suspend a user.",
            errors={"confirm": "confirm must be true."},
        )
    clean_reason = str(reason or "").strip()
    if len(clean_reason) < 3 or len(clean_reason) > 300:
        raise ValidationError(
            message="Validation failed",
            errors={"reason": "Suspension reason must be 3 to 300 characters."},
        )

    target_oid = ObjectId(validate_object_id(target_user_id, "user_id"))
    if str(target_oid) == str(admin_user["_id"]):
        raise AuthorizationError(message="Administrators cannot suspend their own account.", code="FORBIDDEN_SELF_ACTION")

    db = mongo.get_db()
    target = db[USER_COLLECTION].find_one({"_id": target_oid})
    if not target:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    if target.get("role") == "admin":
        raise AuthorizationError(message="Cannot suspend another administrator account.", code="FORBIDDEN_ADMIN_TARGET")

    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": target_oid},
        {"$set": {"account_status": "suspended", "suspension_reason": clean_reason, "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    # Invalidate active sessions immediately
    db[SESSION_COLLECTION].delete_many({"user_id": target_oid})

    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="user_suspended",
        target_type="user",
        target_id=target_oid,
        reason=clean_reason,
    )
    return _safe_admin_user_view(updated or target)


def restore_user_account(
    *,
    admin_user: dict[str, Any],
    target_user_id: str,
    reason: str = "",
    confirm: bool,
) -> dict[str, Any]:
    """Restore a suspended user account to active status and record an audit log."""
    if not confirm:
        raise ValidationError(
            message="Explicit confirmation is required to restore a user.",
            errors={"confirm": "confirm must be true."},
        )
    target_oid = ObjectId(validate_object_id(target_user_id, "user_id"))
    db = mongo.get_db()
    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": target_oid},
        {"$set": {"account_status": "active", "suspension_reason": "", "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="user_restored",
        target_type="user",
        target_id=target_oid,
        reason=reason or "Account restored by administrator",
    )
    return _safe_admin_user_view(updated)


def moderate_review(
    *,
    admin_user: dict[str, Any],
    review_id: str,
    reason: str,
) -> dict[str, Any]:
    """Soft-remove an offending review and record an audit log."""
    clean_reason = str(reason or "").strip() or "Removed by moderator"
    rid = ObjectId(validate_object_id(review_id, "review_id"))
    db = mongo.get_db()
    updated = db[REVIEWS_COLLECTION].find_one_and_update(
        {"_id": rid},
        {"$set": {"status": "removed", "moderation_reason": clean_reason[:300], "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Review not found.", code="REVIEW_NOT_FOUND")
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="review_removed",
        target_type="review",
        target_id=rid,
        reason=clean_reason,
    )
    return {"id": str(rid), "status": updated.get("status")}


def moderate_comment(
    *,
    admin_user: dict[str, Any],
    comment_id: str,
    reason: str,
) -> dict[str, Any]:
    """Soft-remove an offending review comment and record an audit log."""
    clean_reason = str(reason or "").strip() or "Removed by moderator"
    cid = ObjectId(validate_object_id(comment_id, "comment_id"))
    db = mongo.get_db()
    updated = db[REVIEW_COMMENTS_COLLECTION].find_one_and_update(
        {"_id": cid},
        {"$set": {"status": "removed", "moderation_reason": clean_reason[:300], "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise NotFoundError(message="Comment not found.", code="COMMENT_NOT_FOUND")
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="comment_removed",
        target_type="comment",
        target_id=cid,
        reason=clean_reason,
    )
    return {"id": str(cid), "status": updated.get("status")}


def resolve_report_action(
    *,
    admin_user: dict[str, Any],
    report_id: str,
    action: str,
    reason: str = "",
) -> dict[str, Any]:
    """Resolve or dismiss a content report, optionally moderating the target content."""
    act = str(action or "").strip().lower()
    if act not in {"remove_content", "clear_bio", "dismiss"}:
        raise ValidationError(
            message="Validation failed",
            errors={"action": "action must be 'remove_content', 'clear_bio', or 'dismiss'."},
        )

    db = mongo.get_db()
    rid = ObjectId(validate_object_id(report_id, "report_id"))
    report_doc = db[CONTENT_REPORTS_COLLECTION].find_one({"_id": rid})
    if not report_doc:
        raise NotFoundError(message="Content report not found.", code="REPORT_NOT_FOUND")

    target_type = report_doc.get("target_type")
    target_id = report_doc.get("target_id")
    clean_reason = str(reason or "").strip() or report_doc.get("reason", "Moderation action")

    if act == "remove_content":
        if target_type == "review":
            moderate_review(admin_user=admin_user, review_id=target_id, reason=clean_reason)
        elif target_type == "comment":
            moderate_comment(admin_user=admin_user, comment_id=target_id, reason=clean_reason)
    elif act == "clear_bio" and target_type == "profile":
        uid = ObjectId(validate_object_id(target_id, "target_id"))
        db[USER_COLLECTION].update_one(
            {"_id": uid},
            {"$set": {"bio": "", "updated_at": utc_now()}},
        )
        record_admin_audit(
            admin_id=admin_user["_id"],
            admin_username=admin_user.get("username"),
            action="profile_bio_cleared",
            target_type="profile",
            target_id=uid,
            reason=clean_reason,
        )

    new_status = "dismissed" if act == "dismiss" else "resolved"
    updated_report = resolve_content_report(
        report_id,
        admin_id=admin_user["_id"],
        new_status=new_status,
        resolution_note=clean_reason,
    )
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action=f"report_{new_status}",
        target_type="report",
        target_id=report_id,
        reason=clean_reason,
        details={"reported_target_type": target_type, "reported_target_id": target_id},
    )
    return updated_report


def trigger_controlled_quiz_batch(
    *,
    admin_user: dict[str, Any],
    tmdb_id: Any,
    title: str,
    count: Any = 3,
) -> dict[str, Any]:
    """Generate a bounded batch of questions for a movie when bank supply is low."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    clean_title = str(title or "").strip()[:150] or f"Movie #{tid}"
    clean_count = int(validate_number_range(count, "count", min_val=1, max_val=5, integer_only=True))

    questions = quiz_question_service.ensure_questions_for_movies(
        [{"tmdb_id": tid, "media_type": "movie", "title": clean_title}],
        target_count=clean_count,
        difficulty="mixed",
    )
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="ai_quiz_batch_generated",
        target_type="movie",
        target_id=tid,
        reason=f"Controlled batch ({clean_count}) for {clean_title}",
        details={"approved_returned": len(questions)},
    )
    return {"tmdb_id": tid, "approved_count": len(questions)}
