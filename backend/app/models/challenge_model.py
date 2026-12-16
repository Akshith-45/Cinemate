"""MongoDB monthly_challenges and user_challenges models, indexes, and atomic operations."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, ConflictError, NotFoundError, ValidationError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

MONTHLY_CHALLENGES_COLLECTION = "monthly_challenges"
USER_CHALLENGES_COLLECTION = "user_challenges"

_MONTHLY_CHALLENGE_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "challenge_id": "monthly_genre_thriller",
        "title": "Suspense & Shadows",
        "description": "Watch 3 Thriller or Mystery titles this month.",
        "category": "genre",
        "target": 3,
        "reward_points": 60,
        "badge_reward": "Monthly Thrill Seeker",
        "criteria": {"type": "genre", "genres": ["Thriller", "Mystery"], "allow_rewatches": False},
    },
    {
        "challenge_id": "monthly_international_cinema",
        "title": "Passport to Cinema",
        "description": "Watch 2 non-English titles from different languages this month.",
        "category": "international",
        "target": 2,
        "reward_points": 75,
        "badge_reward": "World Cinema Stamp",
        "criteria": {"type": "international_languages", "allow_rewatches": False},
    },
    {
        "challenge_id": "monthly_classic_decades",
        "title": "Golden Era Revival",
        "description": "Watch 2 classic titles released before 2000 this month.",
        "category": "classic",
        "target": 2,
        "reward_points": 65,
        "badge_reward": "Retro Reel",
        "criteria": {"type": "classic_pre_year", "max_year": 1999, "allow_rewatches": False},
    },
    {
        "challenge_id": "monthly_verdict_critic",
        "title": "Voice Your Verdict",
        "description": "Publish 2 reviews with verdicts on eligible titles this month.",
        "category": "verdict",
        "target": 2,
        "reward_points": 55,
        "badge_reward": "Monthly Critic",
        "criteria": {"type": "verdict_reviews", "allow_rewatches": False},
    },
    {
        "challenge_id": "monthly_collection_curator",
        "title": "Monthly Curator",
        "description": "Create at least 1 collection with 3 or more titles this month.",
        "category": "collection",
        "target": 1,
        "reward_points": 50,
        "badge_reward": None,
        "criteria": {"type": "collection_with_items", "min_items": 3},
    },
)


def month_period_bounds(dt: datetime | None = None) -> tuple[str, datetime, datetime]:
    """Return (period_key 'YYYY-MM', month_start_utc, month_end_utc)."""
    ref = dt or utc_now()
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    ref = ref.astimezone(timezone.utc)
    start_dt = datetime(ref.year, ref.month, 1, 0, 0, 0, tzinfo=timezone.utc)
    if ref.month == 12:
        next_m = datetime(ref.year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    else:
        next_m = datetime(ref.year, ref.month + 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    end_dt = next_m - timedelta(microseconds=1)
    return f"{ref.year}-{ref.month:02d}", start_dt, end_dt


def ensure_challenge_indexes(db: Database[Any]) -> None:
    """Create indexes for monthly challenges and user challenge progress."""
    db[MONTHLY_CHALLENGES_COLLECTION].create_indexes(
        [
            IndexModel(
                [("challenge_id", ASCENDING), ("period_key", ASCENDING)],
                unique=True,
                name="uq_challenges_id_period",
            ),
            IndexModel(
                [("period_key", ASCENDING), ("is_active", ASCENDING)],
                name="idx_challenges_period_active",
            ),
        ]
    )
    db[USER_CHALLENGES_COLLECTION].create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("challenge_id", ASCENDING), ("period_key", ASCENDING)],
                unique=True,
                name="uq_user_challenges_pair",
            ),
            IndexModel(
                [("period_key", ASCENDING), ("completed", ASCENDING), ("points_awarded", DESCENDING)],
                name="idx_user_challenges_period_completed",
            ),
        ]
    )


def ensure_monthly_challenges(
    *,
    period_dt: datetime | None = None,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """Idempotently generate challenges for the given UTC month without duplicates."""
    target_db = db if db is not None else mongo.get_db()
    ensure_challenge_indexes(target_db)
    period_key, start_dt, end_dt = month_period_bounds(period_dt)
    now = utc_now()

    for tpl in _MONTHLY_CHALLENGE_TEMPLATES:
        target_db[MONTHLY_CHALLENGES_COLLECTION].update_one(
            {"challenge_id": tpl["challenge_id"], "period_key": period_key},
            {
                "$setOnInsert": {
                    **tpl,
                    "period_key": period_key,
                    "start_date": start_dt,
                    "end_date": end_dt,
                    "is_active": True,
                    "created_at": now,
                }
            },
            upsert=True,
        )

    return list(
        target_db[MONTHLY_CHALLENGES_COLLECTION].find({"period_key": period_key, "is_active": True})
    )


def _coerce_oid(value: Any) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, "user_id")


def join_challenge_record(user_id: Any, challenge_id: str, period_key: str) -> dict[str, Any]:
    """Join an active, non-expired monthly challenge."""
    uid = _coerce_oid(user_id)
    db = mongo.get_db()
    ensure_challenge_indexes(db)
    challenge = db[MONTHLY_CHALLENGES_COLLECTION].find_one(
        {"challenge_id": challenge_id, "period_key": period_key, "is_active": True}
    )
    if not challenge:
        raise NotFoundError(message="Monthly challenge not found.", code="CHALLENGE_NOT_FOUND")

    now = utc_now()
    end_dt = challenge["end_date"]
    if end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)
    if now > end_dt:
        raise ValidationError(
            message="This challenge has already expired.",
            errors={"challenge_id": "Cannot join an expired challenge."},
        )

    doc = {
        "user_id": uid,
        "challenge_id": challenge_id,
        "period_key": period_key,
        "progress": 0,
        "target": int(challenge["target"]),
        "completed": False,
        "completed_at": None,
        "points_awarded": 0,
        "joined_at": now,
        "updated_at": now,
    }
    try:
        res = db[USER_CHALLENGES_COLLECTION].insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="You have already joined this challenge.",
            code="CHALLENGE_ALREADY_JOINED",
        ) from exc


def update_user_challenge_progress(
    user_id: Any,
    challenge: dict[str, Any],
    *,
    progress: int,
) -> tuple[dict[str, Any], bool]:
    """Atomically update challenge progress and award completion points once."""
    uid = _coerce_oid(user_id)
    cid = challenge["challenge_id"]
    pkey = challenge["period_key"]
    target = max(1, int(challenge.get("target", 1)))
    points = int(challenge.get("reward_points", 0))
    now = utc_now()
    clamped = max(0, int(progress))

    try:
        db = mongo.get_db()
        col = db[USER_CHALLENGES_COLLECTION]
        existing = col.find_one({"user_id": uid, "challenge_id": cid, "period_key": pkey})
        if not existing:
            return {}, False

        newly_completed = False
        if clamped >= target:
            completed_doc = col.find_one_and_update(
                {"user_id": uid, "challenge_id": cid, "period_key": pkey, "completed": False},
                {
                    "$set": {
                        "progress": target,
                        "target": target,
                        "completed": True,
                        "completed_at": now,
                        "points_awarded": points,
                        "updated_at": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
            if completed_doc is not None:
                newly_completed = True
                doc = completed_doc
            else:
                doc = existing
        else:
            updated_doc = col.find_one_and_update(
                {"user_id": uid, "challenge_id": cid, "period_key": pkey, "completed": False},
                {"$set": {"progress": clamped, "target": target, "updated_at": now}},
                return_document=ReturnDocument.AFTER,
            )
            doc = updated_doc or existing
        return doc, newly_completed
    except PyMongoError as exc:
        logger.warning("Failed to update user challenge", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to update challenge progress.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
