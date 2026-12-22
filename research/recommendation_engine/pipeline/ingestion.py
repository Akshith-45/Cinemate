"""Stage 1: Data ingestion and strict structural schema validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from research.recommendation_engine.exceptions import SchemaValidationError


@dataclass(frozen=True)
class IngestionResult:
    valid_movies: list[dict[str, Any]]
    quarantined_movies: list[dict[str, Any]]
    valid_interactions: list[dict[str, Any]]
    quarantined_interactions: list[dict[str, Any]]


def _is_valid_movie_schema(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    mid = record.get("movie_id")
    title = record.get("title")
    if isinstance(mid, bool) or not isinstance(mid, int) or mid <= 0:
        return False
    if not isinstance(title, str) or not title.strip():
        return False
    return True


def _is_valid_interaction_schema(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    uid = record.get("user_id")
    mid = record.get("movie_id")
    rating = record.get("rating")
    if not isinstance(uid, str) or not uid.strip():
        return False
    if isinstance(mid, bool) or not isinstance(mid, int) or mid <= 0:
        return False
    if isinstance(rating, bool) or not isinstance(rating, (int, float)):
        return False
    return True


def ingest_and_validate(
    raw_movies: list[dict[str, Any]],
    raw_interactions: list[dict[str, Any]],
) -> IngestionResult:
    """Validate raw movie and interaction records, quarantining malformed entries."""
    if not isinstance(raw_movies, list) or not isinstance(raw_interactions, list):
        raise SchemaValidationError("Input datasets must be lists of dictionaries.")

    valid_movies: list[dict[str, Any]] = []
    quarantined_movies: list[dict[str, Any]] = []
    for rec in raw_movies:
        if _is_valid_movie_schema(rec):
            valid_movies.append(dict(rec))
        else:
            quarantined_movies.append({"record": rec, "reason": "invalid_movie_schema"})

    valid_interactions: list[dict[str, Any]] = []
    quarantined_interactions: list[dict[str, Any]] = []
    for rec in raw_interactions:
        if _is_valid_interaction_schema(rec):
            valid_interactions.append(dict(rec))
        else:
            quarantined_interactions.append({"record": rec, "reason": "invalid_interaction_schema"})

    if not valid_movies:
        raise SchemaValidationError("Zero valid movie records passed schema validation.")

    return IngestionResult(
        valid_movies=valid_movies,
        quarantined_movies=quarantined_movies,
        valid_interactions=valid_interactions,
        quarantined_interactions=quarantined_interactions,
    )
