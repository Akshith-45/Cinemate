"""Stages 2 & 3: Deduplication, missing-value imputation, and outlier clamping."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CleaningResult:
    movies: list[dict[str, Any]]
    interactions: list[dict[str, Any]]
    movie_duplicates_removed: int
    interaction_duplicates_removed: int
    orphan_interactions_removed: int
    missing_values_imputed: int
    outliers_clamped: int


def _median_or_default(values: list[float], default: float) -> float:
    return float(statistics.median(values)) if values else float(default)


def clean_and_deduplicate(
    valid_movies: list[dict[str, Any]],
    valid_interactions: list[dict[str, Any]],
    *,
    reference_year: int = 2026,
) -> CleaningResult:
    """Deduplicate movies/interactions, impute missing values, and clamp outliers."""
    seen_movie_ids: set[int] = set()
    deduped_movies: list[dict[str, Any]] = []
    movie_dups = 0
    for rec in valid_movies:
        mid = int(rec["movie_id"])
        if mid in seen_movie_ids:
            movie_dups += 1
            continue
        seen_movie_ids.add(mid)
        deduped_movies.append(dict(rec))

    runtimes = [
        float(m["runtime_minutes"])
        for m in deduped_movies
        if isinstance(m.get("runtime_minutes"), (int, float))
        and not isinstance(m.get("runtime_minutes"), bool)
        and 30 <= float(m["runtime_minutes"]) <= 300
    ]
    pops = [
        float(m["popularity"])
        for m in deduped_movies
        if isinstance(m.get("popularity"), (int, float))
        and not isinstance(m.get("popularity"), bool)
        and float(m["popularity"]) >= 0
    ]
    votes = [
        float(m["vote_average"])
        for m in deduped_movies
        if isinstance(m.get("vote_average"), (int, float))
        and not isinstance(m.get("vote_average"), bool)
        and 0.0 <= float(m["vote_average"]) <= 10.0
    ]
    years = [
        float(m["release_year"])
        for m in deduped_movies
        if isinstance(m.get("release_year"), int)
        and not isinstance(m.get("release_year"), bool)
        and 1900 <= m["release_year"] <= reference_year + 10
    ]

    median_runtime = round(_median_or_default(runtimes, 115.0), 2)
    median_pop = round(_median_or_default(pops, 50.0), 2)
    median_vote = round(_median_or_default(votes, 7.0), 2)
    median_year = int(round(_median_or_default(years, float(reference_year - 3))))

    imputed = 0
    clamped = 0
    cleaned_movies: list[dict[str, Any]] = []

    for m in deduped_movies:
        rec = dict(m)
        if not isinstance(rec.get("release_year"), int) or isinstance(rec.get("release_year"), bool):
            rec["release_year"] = median_year
            imputed += 1

        if not isinstance(rec.get("director"), str) or not rec["director"].strip():
            rec["director"] = "Unknown Director"
            imputed += 1

        if not isinstance(rec.get("language"), str) or not rec["language"].strip():
            rec["language"] = "unknown"
            imputed += 1

        raw_rt = rec.get("runtime_minutes")
        if raw_rt is None or isinstance(raw_rt, bool) or not isinstance(raw_rt, (int, float)):
            rec["runtime_minutes"] = median_runtime
            imputed += 1
        else:
            rt = float(raw_rt)
            if rt < 30.0 or rt > 300.0:
                clamped += 1
                rt = max(30.0, min(300.0, rt))
            rec["runtime_minutes"] = rt

        raw_pop = rec.get("popularity")
        if raw_pop is None or isinstance(raw_pop, bool) or not isinstance(raw_pop, (int, float)):
            rec["popularity"] = median_pop
            imputed += 1
        else:
            pop = float(raw_pop)
            if pop < 0.0:
                clamped += 1
                pop = 0.0
            rec["popularity"] = pop

        raw_vote = rec.get("vote_average")
        if raw_vote is None or isinstance(raw_vote, bool) or not isinstance(raw_vote, (int, float)):
            rec["vote_average"] = median_vote
            imputed += 1
        else:
            vote = float(raw_vote)
            if vote < 0.0 or vote > 10.0:
                clamped += 1
                vote = max(0.0, min(10.0, vote))
            rec["vote_average"] = vote

        cleaned_movies.append(rec)

    # Deduplicate interactions by (user_id, movie_id), keeping latest timestamp_order
    # and enforcing referential integrity against seen_movie_ids.
    latest_interactions: dict[tuple[str, int], dict[str, Any]] = {}
    interaction_dups = 0
    orphan_removed = 0
    for rec in valid_interactions:
        uid = str(rec["user_id"]).strip()
        mid = int(rec["movie_id"])
        if mid not in seen_movie_ids:
            orphan_removed += 1
            continue
        key = (uid, mid)
        if key in latest_interactions:
            interaction_dups += 1
            if int(rec.get("timestamp_order") or 0) >= int(latest_interactions[key].get("timestamp_order") or 0):
                latest_interactions[key] = {
                    "user_id": uid,
                    "movie_id": mid,
                    "rating": max(0.0, min(10.0, float(rec["rating"]))),
                    "watched": bool(rec.get("watched", True)),
                    "rewatch_count": max(0, int(rec.get("rewatch_count") or 0)),
                    "timestamp_order": int(rec.get("timestamp_order") or 0),
                }
        else:
            latest_interactions[key] = {
                "user_id": uid,
                "movie_id": mid,
                "rating": max(0.0, min(10.0, float(rec["rating"]))),
                "watched": bool(rec.get("watched", True)),
                "rewatch_count": max(0, int(rec.get("rewatch_count") or 0)),
                "timestamp_order": int(rec.get("timestamp_order") or 0),
            }

    return CleaningResult(
        movies=cleaned_movies,
        interactions=list(latest_interactions.values()),
        movie_duplicates_removed=movie_dups,
        interaction_duplicates_removed=interaction_dups,
        orphan_interactions_removed=orphan_removed,
        missing_values_imputed=imputed,
        outliers_clamped=clamped,
    )
