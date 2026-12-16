"""Monthly challenge listing, joining, progress evaluation, and notifications (Phase 5.2)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    COLLECTIONS_COLLECTION,
    MONTHLY_CHALLENGES_COLLECTION,
    REVIEWS_COLLECTION,
    USER_CHALLENGES_COLLECTION,
    ensure_monthly_challenges,
    get_movie_features_batch,
    join_challenge_record,
    month_period_bounds,
    update_user_challenge_progress,
)
from app.services import notification_service
from app.utils.errors import AppError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)


def _coerce_oid(value: Any) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, "user_id")


def _serialize_challenge_with_state(
    challenge: dict[str, Any],
    user_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    start_dt = challenge.get("start_date")
    end_dt = challenge.get("end_date")
    joined = user_doc is not None
    progress = int(user_doc.get("progress", 0)) if user_doc else 0
    target = int(challenge.get("target", 1))
    completed = bool(user_doc.get("completed", False)) if user_doc else False
    completed_at = user_doc.get("completed_at") if user_doc else None

    return {
        "challenge_id": challenge["challenge_id"],
        "period_key": challenge["period_key"],
        "title": challenge["title"],
        "description": challenge["description"],
        "category": challenge["category"],
        "target": target,
        "reward_points": int(challenge.get("reward_points", 0)),
        "badge_reward": challenge.get("badge_reward"),
        "start_date": start_dt.isoformat() if hasattr(start_dt, "isoformat") else start_dt,
        "end_date": end_dt.isoformat() if hasattr(end_dt, "isoformat") else end_dt,
        "joined": joined,
        "progress": target if completed else min(progress, target),
        "completed": completed,
        "completed_at": completed_at.isoformat() if hasattr(completed_at, "isoformat") else completed_at,
        "points_awarded": int(user_doc.get("points_awarded", 0)) if user_doc else 0,
    }


def _compute_challenge_progress(
    uid: ObjectId,
    challenge: dict[str, Any],
    *,
    events: list[dict[str, Any]],
    features_map: dict[tuple[int, str], dict[str, Any]],
    reviews_with_verdicts_count: int,
    qualifying_collections_count: int,
) -> int:
    criteria = challenge.get("criteria") or {}
    ctype = criteria.get("type")
    allow_rewatches = bool(criteria.get("allow_rewatches", False))

    if ctype == "verdict_reviews":
        return reviews_with_verdicts_count
    if ctype == "collection_with_items":
        return qualifying_collections_count

    allowed_types = {"watched", "rewatched"} if allow_rewatches else {"watched"}
    seen_titles: set[tuple[int, str]] = set()
    qualifying_langs: set[str] = set()
    matched = 0

    for ev in events:
        if ev.get("event_type") not in allowed_types:
            continue
        key = (int(ev["tmdb_id"]), ev["media_type"])
        if key in seen_titles:
            continue
        seen_titles.add(key)

        feat = features_map.get(key) or {}
        if not feat:
            continue

        if ctype == "genre":
            target_genres = {g.lower() for g in (criteria.get("genres") or [])}
            ev_genres = {
                str(g["name"]).strip().lower()
                for g in (feat.get("genres") or [])
                if isinstance(g, dict) and g.get("name")
            }
            if target_genres & ev_genres:
                matched += 1
        elif ctype == "international_languages":
            lang = str(feat.get("original_language") or "").strip().lower()
            if lang and lang != "en":
                qualifying_langs.add(lang)
        elif ctype == "classic_pre_year":
            max_year = int(criteria.get("max_year", 1999))
            ry = feat.get("release_year")
            if isinstance(ry, int) and 1900 <= ry <= max_year:
                matched += 1

    if ctype == "international_languages":
        return len(qualifying_langs)
    return matched


def evaluate_user_challenges(
    user_id: Any,
    *,
    period_dt: datetime | None = None,
) -> list[dict[str, Any]]:
    """Evaluate all joined, uncompleted challenges for the active month."""
    uid = _coerce_oid(user_id)
    try:
        db = mongo.get_db()
        challenges = ensure_monthly_challenges(period_dt=period_dt, db=db)
        if not challenges:
            return []
        period_key, start_dt, end_dt = month_period_bounds(period_dt)

        joined_docs = {
            doc["challenge_id"]: doc
            for doc in db[USER_CHALLENGES_COLLECTION].find({"user_id": uid, "period_key": period_key})
        }
        pending_challenges = [
            ch for ch in challenges if ch["challenge_id"] in joined_docs and not joined_docs[ch["challenge_id"]].get("completed")
        ]
        if not pending_challenges:
            return []

        events = list(
            db[ACTIVITY_EVENTS_COLLECTION].find(
                {
                    "user_id": uid,
                    "event_type": {"$in": ["watched", "rewatched"]},
                    "occurred_at": {"$gte": start_dt, "$lte": end_dt},
                }
            )
        )
        all_keys = list({(int(ev["tmdb_id"]), ev["media_type"]) for ev in events})
        features_map = get_movie_features_batch(all_keys) if all_keys else {}

        reviews_with_verdicts_count = db[REVIEWS_COLLECTION].count_documents(
            {
                "user_id": uid,
                "status": "active",
                "verdict_id": {"$ne": None},
                "created_at": {"$gte": start_dt, "$lte": end_dt},
            }
        )
        qualifying_collections_count = db[COLLECTIONS_COLLECTION].count_documents(
            {
                "user_id": uid,
                "items_count": {"$gte": 3},
                "created_at": {"$gte": start_dt, "$lte": end_dt},
            }
        )

        newly_completed: list[dict[str, Any]] = []
        for ch in pending_challenges:
            prog = _compute_challenge_progress(
                uid,
                ch,
                events=events,
                features_map=features_map,
                reviews_with_verdicts_count=int(reviews_with_verdicts_count),
                qualifying_collections_count=int(qualifying_collections_count),
            )
            updated_doc, is_done = update_user_challenge_progress(uid, ch, progress=prog)
            if is_done:
                serialized = _serialize_challenge_with_state(ch, updated_doc)
                newly_completed.append(serialized)
                notification_service.create_notification(
                    recipient_id=uid,
                    sender_id=uid,
                    notification_type="challenge_completed",
                    related_resource_id=f"{ch['period_key']}:{ch['challenge_id']}",
                    related_resource_type="challenge",
                    message=f"Monthly Challenge completed: {ch['title']} (+{ch['reward_points']} pts)!",
                    metadata={"period_key": ch["period_key"], "points": int(ch["reward_points"])},
                )
        return newly_completed
    except PyMongoError as exc:
        logger.warning("Failed to evaluate user challenges", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to evaluate challenges.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def list_user_challenges(user_id: Any, *, period_dt: datetime | None = None) -> dict[str, Any]:
    """List current month's challenges with user progress and historical completed challenges."""
    uid = _coerce_oid(user_id)
    try:
        db = mongo.get_db()
        challenges = ensure_monthly_challenges(period_dt=period_dt, db=db)
        period_key, _, _ = month_period_bounds(period_dt)

        user_map = {
            doc["challenge_id"]: doc
            for doc in db[USER_CHALLENGES_COLLECTION].find({"user_id": uid, "period_key": period_key})
        }
        active_items = [
            _serialize_challenge_with_state(ch, user_map.get(ch["challenge_id"]))
            for ch in challenges
        ]

        history_docs = list(
            db[USER_CHALLENGES_COLLECTION]
            .find({"user_id": uid, "completed": True})
            .sort([("completed_at", DESCENDING)])
            .limit(30)
        )
        history_defs = {
            (d["challenge_id"], d["period_key"]): d
            for d in db[MONTHLY_CHALLENGES_COLLECTION].find(
                {"challenge_id": {"$in": [h["challenge_id"] for h in history_docs]}}
            )
        } if history_docs else {}

        completed_history = [
            _serialize_challenge_with_state(
                history_defs[(h["challenge_id"], h["period_key"])],
                h,
            )
            for h in history_docs
            if (h["challenge_id"], h["period_key"]) in history_defs
        ]

        monthly_points = sum(int(it.get("points_awarded", 0)) for it in active_items if it.get("completed"))
        return {
            "period_key": period_key,
            "active_challenges": active_items,
            "completed_history": completed_history,
            "monthly_points": monthly_points,
        }
    except PyMongoError as exc:
        logger.warning("Failed to list user challenges", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load monthly challenges.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def join_challenge(user_id: Any, challenge_id: str, *, period_dt: datetime | None = None) -> dict[str, Any]:
    """Join an active monthly challenge and immediately evaluate existing qualifying activity."""
    uid = _coerce_oid(user_id)
    period_key, _, _ = month_period_bounds(period_dt)
    ensure_monthly_challenges(period_dt=period_dt)
    join_challenge_record(uid, challenge_id, period_key)
    newly_completed = evaluate_user_challenges(uid, period_dt=period_dt)
    data = list_user_challenges(uid, period_dt=period_dt)
    joined_item = next(
        (c for c in data["active_challenges"] if c["challenge_id"] == challenge_id),
        None,
    )
    return {"challenge": joined_item, "newly_completed": newly_completed}
