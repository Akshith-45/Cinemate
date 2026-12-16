"""MongoDB achievement_definitions and user_achievements models, indexes, and atomic operations."""

from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

ACHIEVEMENT_DEFINITIONS_COLLECTION = "achievement_definitions"
USER_ACHIEVEMENTS_COLLECTION = "user_achievements"

DEFAULT_ACHIEVEMENT_CATALOG: tuple[dict[str, Any], ...] = (
    # A. Movie & TV Watching
    {
        "achievement_id": "first_watch",
        "name": "First Watch",
        "description": "Log your first completed movie on CineMate.",
        "category": "watching",
        "tier": "bronze",
        "points": 15,
        "icon": "🎬",
        "criteria": {"metric": "unique_movies", "target": 1},
    },
    {
        "achievement_id": "cinephile_10",
        "name": "Cinephile",
        "description": "Watch 10 unique movies.",
        "category": "watching",
        "tier": "silver",
        "points": 40,
        "icon": "🍿",
        "criteria": {"metric": "unique_movies", "target": 10},
    },
    {
        "achievement_id": "film_enthusiast_50",
        "name": "Film Enthusiast",
        "description": "Watch 50 unique movies.",
        "category": "watching",
        "tier": "gold",
        "points": 120,
        "icon": "🎞️",
        "criteria": {"metric": "unique_movies", "target": 50},
    },
    {
        "achievement_id": "cinema_addict_100",
        "name": "Cinema Addict",
        "description": "Watch 100 unique movies.",
        "category": "watching",
        "tier": "platinum",
        "points": 250,
        "icon": "🏆",
        "criteria": {"metric": "unique_movies", "target": 100},
    },
    {
        "achievement_id": "century_club",
        "name": "Century Club",
        "description": "Reach 100 unique watched titles across movies and TV shows.",
        "category": "watching",
        "tier": "platinum",
        "points": 300,
        "icon": "💯",
        "criteria": {"metric": "unique_titles", "target": 100},
    },
    {
        "achievement_id": "series_binger_5",
        "name": "Series Explorer",
        "description": "Complete 5 unique TV shows.",
        "category": "watching",
        "tier": "silver",
        "points": 45,
        "icon": "📺",
        "criteria": {"metric": "unique_tv", "target": 5},
    },
    {
        "achievement_id": "rewatch_royalty",
        "name": "Rewatch Royalty",
        "description": "Log 5 rewatches on titles you love.",
        "category": "watching",
        "tier": "silver",
        "points": 50,
        "icon": "🔁",
        "criteria": {"metric": "total_rewatches", "target": 5},
    },
    # B. Genre & Language Exploration
    {
        "achievement_id": "action_explorer",
        "name": "Action Explorer",
        "description": "Watch 10 unique Action movies or shows.",
        "category": "genre",
        "tier": "silver",
        "points": 50,
        "icon": "💥",
        "criteria": {"metric": "genre_count", "genre": "Action", "target": 10},
    },
    {
        "achievement_id": "horror_hunter",
        "name": "Horror Hunter",
        "description": "Explore 10 unique Horror titles.",
        "category": "genre",
        "tier": "silver",
        "points": 50,
        "icon": "👻",
        "criteria": {"metric": "genre_count", "genre": "Horror", "target": 10},
    },
    {
        "achievement_id": "scifi_traveller",
        "name": "Sci-Fi Traveller",
        "description": "Watch 10 unique Science Fiction titles.",
        "category": "genre",
        "tier": "silver",
        "points": 50,
        "icon": "🚀",
        "criteria": {"metric": "genre_count", "genre": "Science Fiction", "target": 10},
    },
    {
        "achievement_id": "genre_adventurer",
        "name": "Genre Adventurer",
        "description": "Watch titles across at least 5 distinct genres.",
        "category": "genre",
        "tier": "bronze",
        "points": 30,
        "icon": "🧭",
        "criteria": {"metric": "distinct_genres", "target": 5},
    },
    {
        "achievement_id": "beyond_hollywood",
        "name": "Beyond Hollywood",
        "description": "Watch titles across 3 or more original languages.",
        "category": "genre",
        "tier": "gold",
        "points": 90,
        "icon": "🌍",
        "criteria": {"metric": "distinct_languages", "target": 3},
    },
    # C. Filmmaker Exploration
    {
        "achievement_id": "director_devotee",
        "name": "Director Devotee",
        "description": "Watch 3 titles directed by the same filmmaker.",
        "category": "filmmaker",
        "tier": "silver",
        "points": 60,
        "icon": "🎥",
        "criteria": {"metric": "max_director_count", "target": 3},
    },
    {
        "achievement_id": "auteur_explorer",
        "name": "Auteur Explorer",
        "description": "Watch films from 10 different directors.",
        "category": "filmmaker",
        "tier": "gold",
        "points": 100,
        "icon": "🎭",
        "criteria": {"metric": "distinct_directors", "target": 10},
    },
    {
        "achievement_id": "filmography_completionist",
        "name": "Filmography Completionist",
        "description": "Watch 5 titles directed by a single filmmaker.",
        "category": "filmmaker",
        "tier": "platinum",
        "points": 180,
        "icon": "👑",
        "criteria": {"metric": "max_director_count", "target": 5},
    },
    # D. Social & Community
    {
        "achievement_id": "first_review",
        "name": "First Review",
        "description": "Publish your first active review on CineMate.",
        "category": "social",
        "tier": "bronze",
        "points": 20,
        "icon": "✍️",
        "criteria": {"metric": "active_reviews", "target": 1},
    },
    {
        "achievement_id": "critical_eye",
        "name": "Critical Eye",
        "description": "Publish 10 active reviews.",
        "category": "social",
        "tier": "gold",
        "points": 110,
        "icon": "📝",
        "criteria": {"metric": "active_reviews", "target": 10},
    },
    {
        "achievement_id": "collection_curator",
        "name": "Collection Curator",
        "description": "Create at least 2 movie or TV collections.",
        "category": "social",
        "tier": "bronze",
        "points": 25,
        "icon": "📚",
        "criteria": {"metric": "collections_count", "target": 2},
    },
    {
        "achievement_id": "movie_companion",
        "name": "Movie Companion",
        "description": "Follow 3 fellow CineMate members.",
        "category": "social",
        "tier": "bronze",
        "points": 25,
        "icon": "🤝",
        "criteria": {"metric": "following_count", "target": 3},
    },
    {
        "achievement_id": "community_voice",
        "name": "Community Voice",
        "description": "Receive 5 likes across your published reviews.",
        "category": "social",
        "tier": "gold",
        "points": 100,
        "icon": "📣",
        "criteria": {"metric": "review_likes_received", "target": 5},
    },
)


def ensure_achievement_indexes(db: Database[Any]) -> None:
    """Create indexes for achievement definitions and user achievements."""
    db[ACHIEVEMENT_DEFINITIONS_COLLECTION].create_indexes(
        [
            IndexModel([("achievement_id", ASCENDING)], unique=True, name="uq_achievement_def_id"),
            IndexModel([("is_active", ASCENDING), ("category", ASCENDING)], name="idx_achievement_def_active_cat"),
        ]
    )
    db[USER_ACHIEVEMENTS_COLLECTION].create_indexes(
        [
            IndexModel(
                [("user_id", ASCENDING), ("achievement_id", ASCENDING)],
                unique=True,
                name="uq_user_achievements_pair",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("unlocked", ASCENDING), ("unlocked_at", DESCENDING)],
                name="idx_user_achievements_unlocked",
            ),
        ]
    )


def seed_achievement_definitions(db: Database[Any] | None = None) -> list[dict[str, Any]]:
    """Idempotently seed achievement definitions without overwriting existing records."""
    target_db = db if db is not None else mongo.get_db()
    ensure_achievement_indexes(target_db)
    now = utc_now()
    for item in DEFAULT_ACHIEVEMENT_CATALOG:
        target_db[ACHIEVEMENT_DEFINITIONS_COLLECTION].update_one(
            {"achievement_id": item["achievement_id"]},
            {
                "$setOnInsert": {
                    **item,
                    "is_active": True,
                    "created_at": now,
                }
            },
            upsert=True,
        )
    return list(target_db[ACHIEVEMENT_DEFINITIONS_COLLECTION].find({"is_active": True}))


def _coerce_oid(value: Any) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, "user_id")


def upsert_user_achievement_progress(
    user_id: Any,
    definition: dict[str, Any],
    *,
    progress: int,
) -> tuple[dict[str, Any], bool]:
    """
    Atomically update progress and unlock achievement exactly once.

    Returns (serialized_record, newly_unlocked_now).
    Already-unlocked achievements are preserved even if current progress later drops.
    """
    uid = _coerce_oid(user_id)
    aid = definition["achievement_id"]
    target = max(1, int((definition.get("criteria") or {}).get("target", 1)))
    points = int(definition.get("points", 0))
    now = utc_now()
    clamped_progress = max(0, int(progress))

    try:
        db = mongo.get_db()
        ensure_achievement_indexes(db)
        col = db[USER_ACHIEVEMENTS_COLLECTION]

        # Ensure baseline row exists atomically
        try:
            col.update_one(
                {"user_id": uid, "achievement_id": aid},
                {
                    "$setOnInsert": {
                        "user_id": uid,
                        "achievement_id": aid,
                        "progress": 0,
                        "target": target,
                        "unlocked": False,
                        "unlocked_at": None,
                        "points_awarded": 0,
                        "created_at": now,
                        "updated_at": now,
                    }
                },
                upsert=True,
            )
        except DuplicateKeyError:
            pass

        newly_unlocked = False
        if clamped_progress >= target:
            # Atomic transition from unlocked=False -> unlocked=True guarantees points awarded once
            unlocked_doc = col.find_one_and_update(
                {"user_id": uid, "achievement_id": aid, "unlocked": False},
                {
                    "$set": {
                        "progress": target,
                        "target": target,
                        "unlocked": True,
                        "unlocked_at": now,
                        "points_awarded": points,
                        "updated_at": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
            if unlocked_doc is not None:
                newly_unlocked = True
                doc = unlocked_doc
            else:
                doc = col.find_one({"user_id": uid, "achievement_id": aid})
        else:
            # Update progress ONLY if not already unlocked (never revoke earned badges)
            updated_doc = col.find_one_and_update(
                {"user_id": uid, "achievement_id": aid, "unlocked": False},
                {
                    "$set": {
                        "progress": clamped_progress,
                        "target": target,
                        "updated_at": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
            doc = updated_doc or col.find_one({"user_id": uid, "achievement_id": aid})

        return _serialize_user_achievement(doc, definition), newly_unlocked
    except PyMongoError as exc:
        logger.warning("Failed to update user achievement", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to update achievement progress.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def _serialize_user_achievement(doc: dict[str, Any], definition: dict[str, Any]) -> dict[str, Any]:
    unlocked_at = doc.get("unlocked_at")
    target = int(doc.get("target", (definition.get("criteria") or {}).get("target", 1)))
    progress = int(doc.get("progress", 0))
    unlocked = bool(doc.get("unlocked", False))
    return {
        "achievement_id": definition["achievement_id"],
        "name": definition["name"],
        "description": definition["description"],
        "category": definition["category"],
        "tier": definition["tier"],
        "points": int(definition["points"]),
        "icon": definition.get("icon", "🏅"),
        "progress": target if unlocked else min(progress, target),
        "target": target,
        "unlocked": unlocked,
        "status": "unlocked" if unlocked else ("in_progress" if progress > 0 else "locked"),
        "unlocked_at": unlocked_at.isoformat() if hasattr(unlocked_at, "isoformat") else unlocked_at,
        "points_awarded": int(doc.get("points_awarded", 0)),
    }
