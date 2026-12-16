"""Achievement evaluation, progress tracking, and reconciliation service (Phase 5.2)."""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from bson import ObjectId
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACHIEVEMENT_DEFINITIONS_COLLECTION,
    COLLECTIONS_COLLECTION,
    DEFAULT_PRIVACY_SETTINGS,
    REVIEWS_COLLECTION,
    USER_ACHIEVEMENTS_COLLECTION,
    USER_COLLECTION,
    USER_FOLLOWS_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    get_movie_features_batch,
    is_following_user,
    seed_achievement_definitions,
    upsert_user_achievement_progress,
)
from app.models.achievement_model import _serialize_user_achievement
from app.services import notification_service
from app.utils.errors import AppError, AuthorizationError, NotFoundError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)


def _coerce_oid(value: Any) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, "user_id")


def _compute_user_metrics(uid: ObjectId) -> dict[str, Any]:
    """Compute factual achievement metrics from persisted CineMate records."""
    db = mongo.get_db()
    states = list(
        db[USER_MOVIE_STATES_COLLECTION].find(
            {
                "user_id": uid,
                "$or": [{"watched": True}, {"watch_count": {"$gt": 0}}],
            }
        )
    )

    unique_movies: set[int] = set()
    unique_tv: set[int] = set()
    total_rewatches = 0
    all_keys: list[tuple[int, str]] = []

    for st in states:
        tid = int(st["tmdb_id"])
        mtype = st["media_type"]
        wc = int(st.get("watch_count", 0))
        if not st.get("watched") and wc <= 0:
            continue
        all_keys.append((tid, mtype))
        if mtype == "tv":
            unique_tv.add(tid)
        else:
            unique_movies.add(tid)
        if wc > 1:
            total_rewatches += wc - 1

    features_map = get_movie_features_batch(all_keys) if all_keys else {}
    genre_counts: Counter[str] = Counter()
    director_counts: Counter[str] = Counter()
    languages: set[str] = set()

    for key in set(all_keys):
        feat = features_map.get(key) or {}
        if not feat:
            continue
        for g in feat.get("genres") or []:
            if isinstance(g, dict) and g.get("name"):
                genre_counts[str(g["name"]).strip()] += 1
        for d in feat.get("directors") or []:
            if isinstance(d, dict) and d.get("name"):
                director_counts[str(d["name"]).strip()] += 1
        lang = str(feat.get("original_language") or "").strip().lower()
        if lang:
            languages.add(lang)

    active_reviews_cursor = db[REVIEWS_COLLECTION].find(
        {"user_id": uid, "status": "active"},
        {"likes_count": 1},
    )
    active_reviews = 0
    review_likes_received = 0
    for rev in active_reviews_cursor:
        active_reviews += 1
        review_likes_received += int(rev.get("likes_count", 0))

    collections_count = db[COLLECTIONS_COLLECTION].count_documents({"user_id": uid})
    following_count = db[USER_FOLLOWS_COLLECTION].count_documents({"follower_id": uid})

    return {
        "unique_movies": len(unique_movies),
        "unique_tv": len(unique_tv),
        "unique_titles": len(unique_movies) + len(unique_tv),
        "total_rewatches": total_rewatches,
        "genre_counts": genre_counts,
        "distinct_genres": len(genre_counts),
        "distinct_languages": len(languages),
        "max_director_count": director_counts.most_common(1)[0][1] if director_counts else 0,
        "distinct_directors": len(director_counts),
        "active_reviews": active_reviews,
        "review_likes_received": review_likes_received,
        "collections_count": int(collections_count),
        "following_count": int(following_count),
    }


def _metric_progress_for_definition(definition: dict[str, Any], metrics: dict[str, Any]) -> int:
    criteria = definition.get("criteria") or {}
    metric = criteria.get("metric")
    if metric == "genre_count":
        genre_name = str(criteria.get("genre") or "").strip()
        return int(metrics["genre_counts"].get(genre_name, 0))
    return int(metrics.get(metric, 0))


def _build_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    total_count = len(items)
    unlocked_items = [it for it in items if it.get("unlocked")]
    total_points = sum(int(it.get("points_awarded", 0)) for it in unlocked_items)
    completion_pct = round((len(unlocked_items) / total_count) * 100, 1) if total_count else 0.0

    by_category: dict[str, dict[str, Any]] = {}
    for it in items:
        cat = it.get("category", "other")
        bucket = by_category.setdefault(cat, {"total": 0, "unlocked": 0})
        bucket["total"] += 1
        if it.get("unlocked"):
            bucket["unlocked"] += 1

    recently_unlocked = sorted(
        unlocked_items,
        key=lambda it: str(it.get("unlocked_at") or ""),
        reverse=True,
    )[:5]

    return {
        "total_points": total_points,
        "unlocked_count": len(unlocked_items),
        "total_count": total_count,
        "completion_percentage": completion_pct,
        "by_category": by_category,
        "recently_unlocked": recently_unlocked,
    }


def evaluate_user_achievements(
    user_id: Any,
    *,
    categories: set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate achievements for user_id, persist progress atomically, and notify on new unlocks."""
    uid = _coerce_oid(user_id)
    try:
        db = mongo.get_db()
        definitions = seed_achievement_definitions(db)
        metrics = _compute_user_metrics(uid)

        all_results: list[dict[str, Any]] = []
        newly_unlocked: list[dict[str, Any]] = []

        existing_map = {
            doc["achievement_id"]: doc
            for doc in db[USER_ACHIEVEMENTS_COLLECTION].find({"user_id": uid})
        }

        for defn in definitions:
            if categories is not None and defn["category"] not in categories:
                existing_doc = existing_map.get(defn["achievement_id"]) or {}
                all_results.append(_serialize_user_achievement(existing_doc, defn))
                continue

            progress = _metric_progress_for_definition(defn, metrics)
            serialized, is_new = upsert_user_achievement_progress(uid, defn, progress=progress)
            all_results.append(serialized)
            if is_new:
                newly_unlocked.append(serialized)
                notification_service.create_notification(
                    recipient_id=uid,
                    sender_id=uid,
                    notification_type="achievement_unlocked",
                    related_resource_id=defn["achievement_id"],
                    related_resource_type="achievement",
                    message=f"Achievement unlocked: {defn['name']} (+{defn['points']} pts)!",
                    metadata={"tier": defn["tier"], "points": int(defn["points"])},
                )

        return {
            "items": all_results,
            "newly_unlocked": newly_unlocked,
            "summary": _build_summary(all_results),
        }
    except PyMongoError as exc:
        logger.warning("Failed to evaluate user achievements", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to evaluate achievements.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def get_user_achievements(user_id: Any, *, viewer_id: Any = None) -> dict[str, Any]:
    """Retrieve stored achievements & progress without expensive full-history recomputation."""
    uid = _coerce_oid(user_id)
    viewer_str = str(_coerce_oid(viewer_id)) if viewer_id is not None else None
    is_owner = viewer_str == str(uid)

    try:
        db = mongo.get_db()
        user_doc = db[USER_COLLECTION].find_one({"_id": uid})
        if not user_doc:
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")
        if not is_owner:
            privacy = {**DEFAULT_PRIVACY_SETTINGS, **(user_doc.get("privacy_settings") or {})}
            visibility = privacy.get("profile_visibility", "public")
            if visibility == "private":
                raise AuthorizationError(
                    message="This user's profile is private.",
                    code="FORBIDDEN_PRIVATE_PROFILE",
                )
            if visibility == "followers" and (not viewer_str or not is_following_user(viewer_str, uid)):
                raise AuthorizationError(
                    message="This user's achievements are visible to followers only.",
                    code="FORBIDDEN_FOLLOWERS_ONLY",
                )

        definitions = seed_achievement_definitions(db)
        stored_docs = list(db[USER_ACHIEVEMENTS_COLLECTION].find({"user_id": uid}))
        if not stored_docs:
            evaluated = evaluate_user_achievements(uid)
            return {"items": evaluated["items"], "summary": evaluated["summary"]}

        stored_map = {doc["achievement_id"]: doc for doc in stored_docs}
        items = [
            _serialize_user_achievement(stored_map.get(defn["achievement_id"]) or {}, defn)
            for defn in definitions
        ]
        return {"items": items, "summary": _build_summary(items)}
    except (NotFoundError, AuthorizationError):
        raise
    except PyMongoError as exc:
        logger.warning("Failed to load user achievements", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load achievements.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
