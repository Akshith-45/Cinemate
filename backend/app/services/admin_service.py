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
    SYSTEM_SETTINGS_COLLECTION,
    USER_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    VALID_ROLES,
    list_admin_audit_logs,
    list_content_reports,
    record_admin_audit,
    resolve_content_report,
)
from app.models.collection_model import COLLECTIONS_COLLECTION
from app.models.gist_model import USER_GISTS_COLLECTION
from app.models.movie_feature_model import MOVIE_FEATURES_COLLECTION
from app.models.recommendation_feedback_model import RECOMMENDATION_FEEDBACK_COLLECTION
from app.models.session_model import SESSION_COLLECTION
from app.models.user_model import utc_now
from app.services import ai_provider_service, quiz_question_service, tmdb_service
from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
from app.utils.validators import (
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
    validate_tmdb_id,
)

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


def _is_valid_rating(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and 0 < float(val) <= 10.0


def get_admin_overview() -> dict[str, Any]:
    """Aggregate CineMate-only platform analytics from MongoDB for the /admin dashboard."""
    db = mongo.get_db()
    now = utc_now()
    active_since = now - timedelta(days=ACTIVE_USER_WINDOW_DAYS)

    total_users = db[USER_COLLECTION].count_documents({})
    suspended_users = db[USER_COLLECTION].count_documents({"account_status": "suspended"})
    active_accounts = db[USER_COLLECTION].count_documents({"account_status": {"$ne": "suspended"}})
    active_sessions = db[SESSION_COLLECTION].count_documents(
        {"expires_at": {"$gt": now}, "revoked_at": None}
    )

    recent_activity_uids = {
        str(uid)
        for uid in db[ACTIVITY_EVENTS_COLLECTION].distinct("user_id", {"occurred_at": {"$gte": active_since}})
        if uid is not None
    }
    session_uids = {
        str(uid)
        for uid in db[SESSION_COLLECTION].distinct(
            "user_id", {"expires_at": {"$gt": now}, "revoked_at": None}
        )
        if uid is not None
    }
    active_users = len(recent_activity_uids | session_uids)

    movie_activity = db[USER_MOVIE_STATES_COLLECTION].count_documents({"media_type": "movie"})
    tv_activity = db[USER_MOVIE_STATES_COLLECTION].count_documents({"media_type": "tv"})
    watched_titles = db[USER_MOVIE_STATES_COLLECTION].count_documents({"watched": True})
    watchlist_titles = db[USER_MOVIE_STATES_COLLECTION].count_documents({"in_watchlist": True})
    liked_titles = db[USER_MOVIE_STATES_COLLECTION].count_documents({"liked": True})
    total_activity_events = db[ACTIVITY_EVENTS_COLLECTION].count_documents({})
    recommendation_feedback_count = db[RECOMMENDATION_FEEDBACK_COLLECTION].count_documents({})

    total_reviews = db[REVIEWS_COLLECTION].count_documents({"status": "active"})
    total_review_comments = db[REVIEW_COMMENTS_COLLECTION].count_documents({"status": "active"})
    total_collections = db[COLLECTIONS_COLLECTION].count_documents({})

    # Deduplicate CineMate user-submitted ratings by (user_id, media_type, tmdb_id)
    # Never substitute TMDB vote_average.
    user_ratings_map: dict[tuple[str, str, int], dict[str, Any]] = {}
    state_rated_cursor = db[USER_MOVIE_STATES_COLLECTION].find(
        {"rating": {"$ne": None}},
        {"user_id": 1, "media_type": 1, "tmdb_id": 1, "rating": 1, "movie_snapshot": 1},
    )
    for doc in state_rated_cursor:
        r = doc.get("rating")
        if not _is_valid_rating(r) or doc.get("user_id") is None or doc.get("tmdb_id") is None:
            continue
        mtype = doc.get("media_type", "movie")
        tid = int(doc["tmdb_id"])
        snap = doc.get("movie_snapshot") or {}
        user_ratings_map[(str(doc["user_id"]), mtype, tid)] = {
            "media_type": mtype,
            "tmdb_id": tid,
            "rating": float(r),
            "title": str(snap.get("title") or "").strip(),
        }

    review_rated_cursor = db[REVIEWS_COLLECTION].find(
        {"status": "active", "rating": {"$ne": None}},
        {"user_id": 1, "media_type": 1, "tmdb_id": 1, "rating": 1, "movie_title": 1},
    )
    for doc in review_rated_cursor:
        r = doc.get("rating")
        if not _is_valid_rating(r) or doc.get("user_id") is None or doc.get("tmdb_id") is None:
            continue
        mtype = doc.get("media_type", "movie")
        tid = int(doc["tmdb_id"])
        key = (str(doc["user_id"]), mtype, tid)
        existing_title = (user_ratings_map.get(key) or {}).get("title", "")
        user_ratings_map[key] = {
            "media_type": mtype,
            "tmdb_id": tid,
            "rating": float(r),
            "title": str(doc.get("movie_title") or existing_title or "").strip(),
        }

    total_ratings = len(user_ratings_map)
    movie_ratings_list = [v for v in user_ratings_map.values() if v["media_type"] == "movie"]
    tv_ratings_count = total_ratings - len(movie_ratings_list)
    avg_rating = round(sum(v["rating"] for v in user_ratings_map.values()) / total_ratings, 2) if total_ratings > 0 else None
    avg_movie_rating = (
        round(sum(v["rating"] for v in movie_ratings_list) / len(movie_ratings_list), 2)
        if movie_ratings_list
        else None
    )

    movie_agg: dict[int, dict[str, Any]] = {}
    for entry in movie_ratings_list:
        tid = entry["tmdb_id"]
        bucket = movie_agg.setdefault(tid, {"tmdb_id": tid, "title": "", "sum": 0.0, "count": 0})
        bucket["sum"] += entry["rating"]
        bucket["count"] += 1
        if entry["title"] and not bucket["title"]:
            bucket["title"] = entry["title"]

    missing_title_ids = [tid for tid, b in movie_agg.items() if not b["title"]]
    if missing_title_ids:
        feat_cursor = db[MOVIE_FEATURES_COLLECTION].find(
            {"media_type": "movie", "tmdb_id": {"$in": missing_title_ids}},
            {"tmdb_id": 1, "title": 1},
        )
        for feat in feat_cursor:
            tid = int(feat["tmdb_id"])
            if tid in movie_agg and feat.get("title"):
                movie_agg[tid]["title"] = str(feat["title"]).strip()

    most_rated_movies = [
        {
            "tmdb_id": b["tmdb_id"],
            "title": b["title"] or f"Movie #{b['tmdb_id']}",
            "rating_count": b["count"],
            "average_rating": round(b["sum"] / b["count"], 2),
        }
        for b in sorted(
            movie_agg.values(),
            key=lambda x: (-x["count"], -(x["sum"] / x["count"]), x["tmdb_id"]),
        )[:10]
    ]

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
            "active_accounts": active_accounts,
            "active_sessions": active_sessions,
            "active_last_7_days": active_users,
            "active_window_days": ACTIVE_USER_WINDOW_DAYS,
            "suspended": suspended_users,
        },
        "ratings": {
            "total": total_ratings,
            "movie_ratings": len(movie_ratings_list),
            "tv_ratings": tv_ratings_count,
            "average": avg_rating,
            "movie_average": avg_movie_rating,
            "most_rated_movies": most_rated_movies,
        },
        "activity": {
            "movie_states": movie_activity,
            "tv_states": tv_activity,
            "total_states": movie_activity + tv_activity,
            "watched_titles": watched_titles,
            "watchlist_titles": watchlist_titles,
            "liked_titles": liked_titles,
            "activity_events": total_activity_events,
            "recommendation_feedback": recommendation_feedback_count,
            "reviews": total_reviews,
            "review_comments": total_review_comments,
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
    """Return safe user details, activity summary, and moderation audit history for an account."""
    oid = ObjectId(validate_object_id(user_id, "user_id"))
    oid_str = str(oid)
    db = mongo.get_db()
    doc = db[USER_COLLECTION].find_one({"_id": oid})
    if not doc:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    user_filter = {"user_id": {"$in": [oid, oid_str]}}
    watched_count = db[USER_MOVIE_STATES_COLLECTION].count_documents({**user_filter, "watched": True})
    watchlist_count = db[USER_MOVIE_STATES_COLLECTION].count_documents({**user_filter, "in_watchlist": True})
    ratings_count = db[USER_MOVIE_STATES_COLLECTION].count_documents(
        {**user_filter, "user_rating": {"$gt": 0}}
    )
    reviews_count = db[REVIEWS_COLLECTION].count_documents({**user_filter, "status": "active"})
    collections_count = db[COLLECTIONS_COLLECTION].count_documents({"owner_id": {"$in": [oid, oid_str]}})
    active_sessions = db[SESSION_COLLECTION].count_documents(
        {**user_filter, "revoked": {"$ne": True}, "expires_at": {"$gt": utc_now()}}
    )

    history = list_admin_audit_logs(target_id=oid_str, page=1, limit=25)
    return {
        "user": _safe_admin_user_view(doc),
        "activity_summary": {
            "watched_count": watched_count,
            "watchlist_count": watchlist_count,
            "ratings_count": ratings_count,
            "reviews_count": reviews_count,
            "collections_count": collections_count,
            "active_sessions": active_sessions,
        },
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


def update_user_role(
    *,
    admin_user: dict[str, Any],
    target_user_id: str,
    role: str,
    confirm: bool,
    reason: str = "",
) -> dict[str, Any]:
    """Securely update a user's role with confirmation and self-protection."""
    if not confirm:
        raise ValidationError(
            message="Explicit confirmation is required to change a user role.",
            errors={"confirm": "confirm must be true."},
        )
    clean_role = str(role or "").strip().lower()
    if clean_role not in VALID_ROLES:
        raise ValidationError(
            message="Validation failed",
            errors={"role": "role must be 'user' or 'admin'."},
        )
    target_oid = ObjectId(validate_object_id(target_user_id, "user_id"))
    if str(target_oid) == str(admin_user["_id"]) and clean_role != "admin":
        raise AuthorizationError(
            message="Administrators cannot demote their own account.",
            code="FORBIDDEN_SELF_ACTION",
        )
    db = mongo.get_db()
    target = db[USER_COLLECTION].find_one({"_id": target_oid})
    if not target:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
    updated = db[USER_COLLECTION].find_one_and_update(
        {"_id": target_oid},
        {"$set": {"role": clean_role, "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="user_role_updated",
        target_type="user",
        target_id=target_oid,
        reason=str(reason or "").strip() or f"Role changed to {clean_role}",
        details={"previous_role": target.get("role", "user"), "new_role": clean_role},
    )
    return _safe_admin_user_view(updated or target)


def inspect_catalog_item(tmdb_id: Any, media_type: Any = "movie") -> dict[str, Any]:
    """Inspect TMDB metadata alongside local CineMate engagement counts."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    details = (
        tmdb_service.get_tv_details(tid)
        if mtype == "tv"
        else tmdb_service.get_movie_details(tid)
    )
    db = mongo.get_db()
    watched_count = db[USER_MOVIE_STATES_COLLECTION].count_documents(
        {"tmdb_id": tid, "media_type": mtype, "watched": True}
    )
    watchlist_count = db[USER_MOVIE_STATES_COLLECTION].count_documents(
        {"tmdb_id": tid, "media_type": mtype, "in_watchlist": True}
    )
    reviews_count = db[REVIEWS_COLLECTION].count_documents(
        {"tmdb_id": tid, "media_type": mtype, "status": "active"}
    )
    questions_count = db[QUIZ_QUESTIONS_COLLECTION].count_documents(
        {"tmdb_id": tid, "media_type": mtype, "status": "approved"}
    )
    return {
        "tmdb_id": tid,
        "media_type": mtype,
        "title": details.get("title") or details.get("name") or f"TMDB #{tid}",
        "release_date": details.get("release_date") or details.get("first_air_date") or "",
        "status": details.get("status") or "",
        "poster_path": details.get("poster_path"),
        "vote_average": details.get("vote_average"),
        "popularity": details.get("popularity"),
        "genres": details.get("genres") or [],
        "local_stats": {
            "watched_count": watched_count,
            "watchlist_count": watchlist_count,
            "reviews_count": reviews_count,
            "approved_quiz_questions": questions_count,
        },
    }


def get_featured_catalog() -> dict[str, Any]:
    """Retrieve curated Editor's Picks and Talk of the Town lists."""
    db = mongo.get_db()
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "featured_catalog"}) or {}
    return {
        "editor_picks": list(doc.get("editor_picks") or []),
        "talk_of_the_town": list(doc.get("talk_of_the_town") or []),
        "updated_at": doc["updated_at"].isoformat() if hasattr(doc.get("updated_at"), "isoformat") else None,
    }


def _normalize_curated_items(items: Any, field_name: str) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be a list."},
        )
    cleaned: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for raw in items[:20]:
        if not isinstance(raw, dict):
            continue
        tid = validate_tmdb_id(raw.get("tmdb_id"), f"{field_name}.tmdb_id")
        mtype = validate_media_type(raw.get("media_type", "movie"), f"{field_name}.media_type")
        if (mtype, tid) in seen:
            continue
        seen.add((mtype, tid))
        title = str(raw.get("title") or "").strip()[:160] or f"TMDB #{tid}"
        poster_path = str(raw.get("poster_path") or "").strip()[:255] or None
        release_date = str(raw.get("release_date") or "").strip()[:20]
        cleaned.append(
            {
                "id": tid,
                "tmdb_id": tid,
                "media_type": mtype,
                "title": title,
                "poster_path": poster_path,
                "release_date": release_date,
                "note": str(raw.get("note") or "").strip()[:120],
            }
        )
    return cleaned


def update_featured_catalog(
    *,
    admin_user: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Update curated Editor's Picks and/or Talk of the Town sections."""
    updates: dict[str, Any] = {}
    if "editor_picks" in payload:
        updates["editor_picks"] = _normalize_curated_items(payload["editor_picks"], "editor_picks")
    if "talk_of_the_town" in payload:
        updates["talk_of_the_town"] = _normalize_curated_items(
            payload["talk_of_the_town"], "talk_of_the_town"
        )
    if not updates:
        raise ValidationError(
            message="Validation failed",
            errors={"catalog": "Provide editor_picks or talk_of_the_town."},
        )
    updates["updated_at"] = utc_now()
    updates["updated_by"] = str(admin_user["_id"])

    db = mongo.get_db()
    db[SYSTEM_SETTINGS_COLLECTION].update_one(
        {"_id": "featured_catalog"},
        {"$set": updates},
        upsert=True,
    )
    record_admin_audit(
        admin_id=admin_user["_id"],
        admin_username=admin_user.get("username"),
        action="featured_catalog_updated",
        target_type="system",
        target_id="featured_catalog",
        reason="Updated curated movie/TV sections",
        details={k: len(v) for k, v in updates.items() if isinstance(v, list)},
    )
    return get_featured_catalog()


def list_admin_quizzes(
    *,
    status: str = "",
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """List quiz battle rooms and summary stats for Admin Quiz Management."""
    clean_page = validate_pagination_page(page, max_page=1000)
    raw_limit = int(limit.strip()) if isinstance(limit, str) and limit.strip().isdigit() else limit
    clean_limit = int(validate_number_range(raw_limit, "limit", min_val=1, max_val=50, integer_only=True))

    query: dict[str, Any] = {}
    if status in {"lobby", "active", "completed", "cancelled"}:
        query["status"] = status

    db = mongo.get_db()
    total = db[QUIZ_ROOMS_COLLECTION].count_documents(query)
    skip = (clean_page - 1) * clean_limit
    docs = list(
        db[QUIZ_ROOMS_COLLECTION]
        .find(query)
        .sort([("created_at", DESCENDING), ("_id", DESCENDING)])
        .skip(skip)
        .limit(clean_limit)
    )
    items = [
        {
            "id": str(d["_id"]),
            "room_code": d.get("room_code", ""),
            "status": d.get("status", "lobby"),
            "visibility": d.get("visibility", "private"),
            "question_count": int(d.get("question_count", 0)),
            "round_duration_seconds": int(d.get("round_duration_seconds", 25)),
            "participant_count": len(d.get("participants") or []),
            "selected_movies": [m.get("title") for m in (d.get("selected_movies") or []) if m.get("title")],
            "created_at": d["created_at"].isoformat() if hasattr(d.get("created_at"), "isoformat") else None,
        }
        for d in docs
    ]
    return {
        "items": items,
        "page": clean_page,
        "limit": clean_limit,
        "total": total,
        "has_next": clean_page * clean_limit < total,
    }
