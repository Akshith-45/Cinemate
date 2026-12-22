"""MongoDB movie_features collection model, indexes, and persistence operations."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import DatabaseConnectionError, ValidationError
from app.utils.validators import validate_media_type, validate_number_range, validate_tmdb_id

logger = logging.getLogger(__name__)

MOVIE_FEATURES_COLLECTION = "movie_features"


def _resolve_db(db: Database[Any] | None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _serialize_movie_feature(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "tmdb_id": int(doc["tmdb_id"]),
        "media_type": doc["media_type"],
        "title": doc.get("title", ""),
        "original_title": doc.get("original_title", ""),
        "overview": doc.get("overview", ""),
        "tagline": doc.get("tagline", ""),
        "poster_path": doc.get("poster_path"),
        "backdrop_path": doc.get("backdrop_path"),
        "release_date": doc.get("release_date"),
        "release_year": doc.get("release_year"),
        "runtime_minutes": doc.get("runtime_minutes"),
        "original_language": doc.get("original_language"),
        "spoken_languages": list(doc.get("spoken_languages") or []),
        "origin_countries": list(doc.get("origin_countries") or []),
        "popularity": doc.get("popularity"),
        "vote_average": doc.get("vote_average"),
        "vote_count": doc.get("vote_count"),
        "genres": list(doc.get("genres") or []),
        "genre_ids": list(doc.get("genre_ids") or []),
        "keywords": list(doc.get("keywords") or []),
        "keyword_names": list(doc.get("keyword_names") or []),
        "cast": list(doc.get("cast") or []),
        "directors": list(doc.get("directors") or []),
        "writers": list(doc.get("writers") or []),
        "crew": list(doc.get("crew") or []),
        "belongs_to_collection": doc.get("belongs_to_collection"),
        "production_companies": list(doc.get("production_companies") or []),
        "themes": list(doc.get("themes") or []),
        "storytelling_patterns": list(doc.get("storytelling_patterns") or []),
        "tone": list(doc.get("tone") or []),
        "normalized_tags": list(doc.get("normalized_tags") or []),
        "source": doc.get("source", "tmdb"),
        "extracted_at": _as_utc(doc.get("extracted_at")),
        "expires_at": _as_utc(doc.get("expires_at")),
        "created_at": _as_utc(doc["created_at"]),
        "updated_at": _as_utc(doc["updated_at"]),
    }


def ensure_movie_feature_indexes(db: Database[Any] | None = None) -> None:
    """Create unique (media_type, tmdb_id) and recommendation query indexes idempotently."""
    target_db = _resolve_db(db)
    try:
        target_db[MOVIE_FEATURES_COLLECTION].create_indexes(
            [
                IndexModel(
                    [("media_type", ASCENDING), ("tmdb_id", ASCENDING)],
                    unique=True,
                    name="uq_movie_features_media_tmdb",
                ),
                IndexModel(
                    [("media_type", ASCENDING), ("genre_ids", ASCENDING)],
                    name="idx_movie_features_media_genres",
                ),
                IndexModel(
                    [("normalized_tags", ASCENDING)],
                    name="idx_movie_features_normalized_tags",
                ),
                IndexModel(
                    [("release_year", DESCENDING), ("popularity", DESCENDING)],
                    name="idx_movie_features_year_popularity",
                ),
                IndexModel(
                    [("updated_at", DESCENDING)],
                    name="idx_movie_features_updated_at",
                ),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure movie_features indexes",
            extra={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize movie feature indexes.",
            details={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_movie_feature(
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Retrieve a persisted feature document by TMDB ID and media type."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    target_db = _resolve_db(db)

    try:
        doc = target_db[MOVIE_FEATURES_COLLECTION].find_one(
            {"media_type": mtype, "tmdb_id": tid}
        )
        return _serialize_movie_feature(doc) if doc else None
    except PyMongoError as exc:
        logger.error(
            "Failed to read movie feature",
            extra={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to read movie feature.",
            details={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def upsert_movie_feature(
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    feature_data: dict[str, Any],
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Insert or update a movie/TV feature document atomically without duplicates."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    if not isinstance(feature_data, dict):
        raise ValidationError(errors={"feature_data": "feature_data must be a dictionary."})

    target_db = _resolve_db(db)
    ensure_movie_feature_indexes(target_db)

    now = utc_now()
    set_fields = {
        "title": str(feature_data.get("title") or ""),
        "original_title": str(feature_data.get("original_title") or ""),
        "overview": str(feature_data.get("overview") or ""),
        "tagline": str(feature_data.get("tagline") or ""),
        "poster_path": feature_data.get("poster_path"),
        "backdrop_path": feature_data.get("backdrop_path"),
        "release_date": feature_data.get("release_date"),
        "release_year": feature_data.get("release_year"),
        "runtime_minutes": feature_data.get("runtime_minutes"),
        "original_language": feature_data.get("original_language"),
        "spoken_languages": list(feature_data.get("spoken_languages") or []),
        "origin_countries": list(feature_data.get("origin_countries") or []),
        "popularity": feature_data.get("popularity"),
        "vote_average": feature_data.get("vote_average"),
        "vote_count": feature_data.get("vote_count"),
        "genres": list(feature_data.get("genres") or []),
        "genre_ids": list(feature_data.get("genre_ids") or []),
        "keywords": list(feature_data.get("keywords") or []),
        "keyword_names": list(feature_data.get("keyword_names") or []),
        "cast": list(feature_data.get("cast") or []),
        "directors": list(feature_data.get("directors") or []),
        "writers": list(feature_data.get("writers") or []),
        "crew": list(feature_data.get("crew") or []),
        "belongs_to_collection": feature_data.get("belongs_to_collection"),
        "production_companies": list(feature_data.get("production_companies") or []),
        "themes": list(feature_data.get("themes") or []),
        "storytelling_patterns": list(feature_data.get("storytelling_patterns") or []),
        "tone": list(feature_data.get("tone") or []),
        "normalized_tags": list(feature_data.get("normalized_tags") or []),
        "source": str(feature_data.get("source") or "tmdb"),
        "extracted_at": _as_utc(feature_data.get("extracted_at")) or now,
        "expires_at": _as_utc(feature_data.get("expires_at")),
        "updated_at": now,
    }

    try:
        doc = target_db[MOVIE_FEATURES_COLLECTION].find_one_and_update(
            {"media_type": mtype, "tmdb_id": tid},
            {
                "$set": set_fields,
                "$setOnInsert": {
                    "tmdb_id": tid,
                    "media_type": mtype,
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return _serialize_movie_feature(doc)
    except DuplicateKeyError:
        doc = target_db[MOVIE_FEATURES_COLLECTION].find_one(
            {"media_type": mtype, "tmdb_id": tid}
        )
        if doc:
            return _serialize_movie_feature(doc)
        raise DatabaseConnectionError(
            message="Duplicate movie feature conflict.",
            details={"collection": MOVIE_FEATURES_COLLECTION},
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to persist movie feature",
            extra={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to save movie feature.",
            details={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def list_movie_features(
    *,
    media_type: Any = None,
    limit: int = 50,
    skip: int = 0,
    db: Database[Any] | None = None,
) -> list[dict[str, Any]]:
    """List persisted movie/TV feature documents sorted by popularity."""
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=200, integer_only=True)
    )
    validated_skip = int(
        validate_number_range(skip, "skip", min_val=0, max_val=100_000, integer_only=True)
    )
    query: dict[str, Any] = {}
    if media_type is not None:
        query["media_type"] = validate_media_type(media_type, "media_type")

    target_db = _resolve_db(db)
    try:
        cursor = (
            target_db[MOVIE_FEATURES_COLLECTION]
            .find(query)
            .sort("popularity", DESCENDING)
            .skip(validated_skip)
            .limit(validated_limit)
        )
        return [_serialize_movie_feature(doc) for doc in cursor]
    except PyMongoError as exc:
        logger.error(
            "Failed to list movie features",
            extra={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to list movie features.",
            details={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def get_movie_features_batch(
    items: list[tuple[int, str]],
    *,
    db: Database[Any] | None = None,
) -> dict[tuple[int, str], dict[str, Any]]:
    """Batch-load persisted features for a list of (tmdb_id, media_type) pairs."""
    if not items:
        return {}
    or_filters = [
        {
            "tmdb_id": validate_tmdb_id(tid, "tmdb_id"),
            "media_type": validate_media_type(mtype, "media_type"),
        }
        for tid, mtype in items
    ]
    target_db = _resolve_db(db)
    try:
        cursor = target_db[MOVIE_FEATURES_COLLECTION].find({"$or": or_filters})
        return {(int(doc["tmdb_id"]), doc["media_type"]): _serialize_movie_feature(doc) for doc in cursor}
    except PyMongoError as exc:
        logger.error(
            "Failed to batch-load movie features",
            extra={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to load movie features.",
            details={"collection": MOVIE_FEATURES_COLLECTION, "error_type": type(exc).__name__},
        ) from exc
