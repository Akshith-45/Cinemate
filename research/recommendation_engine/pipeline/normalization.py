"""Stage 4: Canonical text normalization, numeric min-max scaling, and release tagging."""

from __future__ import annotations

import re
from typing import Any

from research.recommendation_engine.models import CleanInteractionRecord, CleanMovieRecord


_WHITESPACE_RE = re.compile(r"\s+")


def _canonical_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", value.strip())


def _min_max(val: float, low: float, high: float) -> float:
    if high <= low:
        return 0.5
    return round((val - low) / (high - low), 6)


def normalize_and_standardize(
    cleaned_movies: list[dict[str, Any]],
    cleaned_interactions: list[dict[str, Any]],
    *,
    reference_year: int = 2026,
) -> tuple[list[CleanMovieRecord], list[CleanInteractionRecord]]:
    """Normalize text tokens, scale numeric attributes to [0, 1], and return typed records."""
    pops = [float(m["popularity"]) for m in cleaned_movies]
    votes = [float(m["vote_average"]) for m in cleaned_movies]
    runtimes = [float(m["runtime_minutes"]) for m in cleaned_movies]

    min_pop, max_pop = min(pops), max(pops)
    min_vote, max_vote = min(votes), max(votes)
    min_rt, max_rt = min(runtimes), max(runtimes)

    normalized_movies: list[CleanMovieRecord] = []
    for m in cleaned_movies:
        title = _canonical_text(str(m["title"]))
        genres = tuple(
            dict.fromkeys(
                _canonical_text(str(g)).title()
                for g in (m.get("genres") or [])
                if str(g).strip()
            )
        )
        cast = tuple(
            dict.fromkeys(
                _canonical_text(str(c))
                for c in (m.get("cast") or [])
                if str(c).strip()
            )
        )
        director = _canonical_text(str(m["director"]))
        franchise = _canonical_text(str(m["franchise"])) if m.get("franchise") else None
        language = _canonical_text(str(m["language"])).lower()
        rel_year = int(m["release_year"])

        normalized_movies.append(
            CleanMovieRecord(
                movie_id=int(m["movie_id"]),
                title=title,
                title_normalized=title.lower(),
                release_year=rel_year,
                genres=genres,
                director=director,
                cast=cast,
                franchise=franchise,
                language=language,
                runtime_minutes=float(m["runtime_minutes"]),
                popularity=float(m["popularity"]),
                vote_average=float(m["vote_average"]),
                popularity_scaled=_min_max(float(m["popularity"]), min_pop, max_pop),
                vote_scaled=_min_max(float(m["vote_average"]), min_vote, max_vote),
                runtime_scaled=_min_max(float(m["runtime_minutes"]), min_rt, max_rt),
                is_released=(rel_year <= reference_year),
            )
        )

    normalized_interactions = [
        CleanInteractionRecord(
            user_id=str(i["user_id"]),
            movie_id=int(i["movie_id"]),
            rating=float(i["rating"]),
            watched=bool(i["watched"]),
            rewatch_count=int(i["rewatch_count"]),
            timestamp_order=int(i["timestamp_order"]),
        )
        for i in cleaned_interactions
    ]

    return normalized_movies, normalized_interactions
