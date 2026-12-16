"""Friend leaderboard service reusing existing follow relationships and privacy rules."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACHIEVEMENT_DEFINITIONS_COLLECTION,
    USER_ACHIEVEMENTS_COLLECTION,
    USER_CHALLENGES_COLLECTION,
    USER_COLLECTION,
    list_following_user_ids,
    month_period_bounds,
)
from app.services.review_service import build_safe_author_summary
from app.utils.errors import AppError, ValidationError
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page

logger = logging.getLogger(__name__)

VALID_LEADERBOARD_CATEGORIES = frozenset(
    {
        "achievement_points",
        "unlocked_badges",
        "monthly_challenge_points",
        "challenges_completed",
        "genre_achievements",
    }
)


def _coerce_oid(value: Any) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, "user_id")


def _parse_int_limit(value: Any, *, max_val: int) -> int:
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    return int(validate_number_range(value, field_name="limit", min_val=1, max_val=max_val, integer_only=True))


def get_friends_leaderboard(
    viewer_id: Any,
    *,
    category: Any = "achievement_points",
    scope: Any = "all_time",
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """Rank viewer + followed active non-private users deterministically."""
    v_oid = _coerce_oid(viewer_id)
    clean_cat = str(category or "achievement_points").strip().lower()
    if clean_cat not in VALID_LEADERBOARD_CATEGORIES:
        raise ValidationError(
            message="Validation failed",
            errors={"category": "Unsupported leaderboard category."},
        )
    clean_scope = str(scope or "all_time").strip().lower()
    if clean_scope not in {"all_time", "monthly"}:
        raise ValidationError(
            message="Validation failed",
            errors={"scope": "scope must be 'all_time' or 'monthly'."},
        )
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _parse_int_limit(limit, max_val=50)

    try:
        db = mongo.get_db()
        following_oids = list_following_user_ids(v_oid)
        candidate_oids = list({v_oid, *following_oids})

        users = list(
            db[USER_COLLECTION].find(
                {
                    "_id": {"$in": candidate_oids},
                    "account_status": "active",
                    "$or": [
                        {"_id": v_oid},
                        {"privacy_settings.profile_visibility": {"$ne": "private"}},
                    ],
                }
            )
        )
        visible_oids = [u["_id"] for u in users]
        period_key, month_start, month_end = month_period_bounds()

        genre_ach_ids = {
            d["achievement_id"]
            for d in db[ACHIEVEMENT_DEFINITIONS_COLLECTION].find({"category": "genre"}, {"achievement_id": 1})
        }

        ach_query: dict[str, Any] = {"user_id": {"$in": visible_oids}, "unlocked": True}
        if clean_scope == "monthly":
            ach_query["unlocked_at"] = {"$gte": month_start, "$lte": month_end}
        ach_docs = list(db[USER_ACHIEVEMENTS_COLLECTION].find(ach_query))

        ch_query: dict[str, Any] = {"user_id": {"$in": visible_oids}, "completed": True}
        if clean_scope == "monthly":
            ch_query["period_key"] = period_key
        ch_docs = list(db[USER_CHALLENGES_COLLECTION].find(ch_query))

        stats_by_uid: dict[str, dict[str, int]] = {
            str(u["_id"]): {
                "achievement_points": 0,
                "unlocked_badges": 0,
                "monthly_challenge_points": 0,
                "challenges_completed": 0,
                "genre_achievements": 0,
            }
            for u in users
        }

        for doc in ach_docs:
            bucket = stats_by_uid.get(str(doc["user_id"]))
            if not bucket:
                continue
            bucket["achievement_points"] += int(doc.get("points_awarded", 0))
            bucket["unlocked_badges"] += 1
            if doc.get("achievement_id") in genre_ach_ids:
                bucket["genre_achievements"] += 1

        for doc in ch_docs:
            bucket = stats_by_uid.get(str(doc["user_id"]))
            if not bucket:
                continue
            bucket["challenges_completed"] += 1
            if doc.get("period_key") == period_key:
                bucket["monthly_challenge_points"] += int(doc.get("points_awarded", 0))

        entries: list[dict[str, Any]] = []
        for u in users:
            uid_str = str(u["_id"])
            st = stats_by_uid[uid_str]
            score = int(st[clean_cat])
            summary = build_safe_author_summary(u) or {"id": uid_str}
            entries.append(
                {
                    "user": summary,
                    "is_self": uid_str == str(v_oid),
                    "score": score,
                    "stats": st,
                    "_sort": (
                        -score,
                        -st["unlocked_badges"],
                        -st["achievement_points"],
                        str(u.get("username_lower") or u.get("display_name") or "").lower(),
                        uid_str,
                    ),
                }
            )

        entries.sort(key=lambda e: e["_sort"])
        for idx, entry in enumerate(entries, start=1):
            entry["rank"] = idx
            entry.pop("_sort", None)

        total = len(entries)
        start = (clean_page - 1) * clean_limit
        paged = entries[start : start + clean_limit]
        return {
            "category": clean_cat,
            "scope": clean_scope,
            "period_key": period_key,
            "items": paged,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "has_next": start + clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to build leaderboard", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load leaderboard.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
