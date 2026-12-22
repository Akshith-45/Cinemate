"""Reproducible synthetic movie & interaction dataset generator.

Generates realistic dirty records (duplicates, missing values, inconsistent
casing, out-of-range scores, and unreleased titles) so every data-engineering
stage performs verifiable cleaning and normalization. Clearly marked as
synthetic research data — never mixed with live CineMate MongoDB analytics.
"""

from __future__ import annotations

import random
from typing import Any


_GENRE_CLUSTERS: tuple[tuple[str, ...], ...] = (
    ("Science Fiction", "Action", "Adventure"),
    ("Drama", "Thriller", "Mystery"),
    ("Action", "Crime", "Thriller"),
    ("Comedy", "Romance", "Drama"),
    ("Animation", "Adventure", "Family"),
    ("Horror", "Mystery", "Thriller"),
)

_DIRECTORS: tuple[str, ...] = (
    "Christopher Nolan",
    "Denis Villeneuve",
    "S. S. Rajamouli",
    "Greta Gerwig",
    "Bong Joon-ho",
    "Ridley Scott",
    "James Cameron",
    "Jordan Peele",
)

_CAST_POOL: tuple[str, ...] = (
    "Cillian Murphy",
    "Zendaya",
    "Timothee Chalamet",
    "Florence Pugh",
    "Prabhas",
    "Rebecca Ferguson",
    "Robert Downey Jr.",
    "Song Kang-ho",
    "Margot Robbie",
    "Ryan Gosling",
    "Daniel Kaluuya",
    "Scarlett Johansson",
)

_FRANCHISES: tuple[str | None, ...] = (
    "Dune Saga",
    "Avengers Universe",
    "Baahubali",
    "Spider-Verse",
    None,
    None,
    None,
    None,
)

_LANGUAGES: tuple[str, ...] = ("en", "hi", "te", "ko", "ja")


def generate_synthetic_dataset(
    *,
    num_movies: int = 120,
    num_users: int = 40,
    seed: int = 42,
    reference_year: int = 2026,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return `(raw_movies, raw_interactions)` with controlled data-quality defects."""
    rng = random.Random(seed)
    raw_movies: list[dict[str, Any]] = []

    for idx in range(1, num_movies + 1):
        cluster_idx = idx % len(_GENRE_CLUSTERS)
        genres = list(_GENRE_CLUSTERS[cluster_idx])
        if idx % 5 == 0:
            genres = [g.lower() if idx % 2 == 0 else f"  {g}  " for g in genres]
        franchise = _FRANCHISES[idx % len(_FRANCHISES)]
        director = _DIRECTORS[idx % len(_DIRECTORS)]
        cast = [
            _CAST_POOL[(idx + offset) % len(_CAST_POOL)]
            for offset in range(3)
        ]
        # Inject 5% unreleased future titles for release-eligibility testing
        if idx % 20 == 0:
            release_year: Any = reference_year + 2
        elif idx % 17 == 0:
            release_year = None  # missing value for imputation
        else:
            release_year = rng.randint(1995, reference_year)

        runtime: Any = None if idx % 13 == 0 else rng.randint(88, 185)
        if idx % 29 == 0:
            runtime = 999  # outlier for clamping

        vote_avg: Any = round(rng.uniform(5.2, 9.4), 2)
        if idx % 19 == 0:
            vote_avg = 14.5  # invalid upper outlier for clamping
        elif idx % 23 == 0:
            vote_avg = None

        raw_movies.append(
            {
                "movie_id": idx,
                "title": f"  Synthetic Film {idx}: {genres[0].strip().title()}  ",
                "release_year": release_year,
                "genres": genres,
                "director": None if idx % 16 == 0 else director,
                "cast": cast,
                "franchise": franchise,
                "language": None if idx % 18 == 0 else _LANGUAGES[idx % len(_LANGUAGES)],
                "runtime_minutes": runtime,
                "popularity": None if idx % 15 == 0 else round(rng.uniform(12.0, 240.0), 2),
                "vote_average": vote_avg,
            }
        )

    # Inject duplicate movie records and 2 malformed records
    raw_movies.append(dict(raw_movies[0]))
    raw_movies.append(dict(raw_movies[4]))
    raw_movies.append({"movie_id": "invalid-id", "title": ""})
    raw_movies.append({"movie_id": -5, "title": "Bad Negative ID"})

    raw_interactions: list[dict[str, Any]] = []
    ts = 1
    for u_idx in range(1, num_users + 1):
        user_id = f"syn_user_{u_idx:03d}"
        preferred_cluster = u_idx % len(_GENRE_CLUSTERS)
        candidate_ids = [
            m["movie_id"]
            for m in raw_movies
            if isinstance(m.get("movie_id"), int)
            and m["movie_id"] > 0
            and (m["movie_id"] % len(_GENRE_CLUSTERS) == preferred_cluster or rng.random() < 0.25)
        ]
        chosen = rng.sample(candidate_ids, k=min(len(candidate_ids), rng.randint(8, 16)))
        for mid in chosen:
            is_preferred = mid % len(_GENRE_CLUSTERS) == preferred_cluster
            rating = round(rng.uniform(7.5, 9.8) if is_preferred else rng.uniform(4.5, 7.8), 1)
            raw_interactions.append(
                {
                    "user_id": user_id,
                    "movie_id": mid,
                    "rating": rating,
                    "watched": True,
                    "rewatch_count": rng.randint(0, 2) if is_preferred else 0,
                    "timestamp_order": ts,
                }
            )
            ts += 1

    # Inject duplicate and invalid interactions
    if raw_interactions:
        raw_interactions.append(dict(raw_interactions[0]))
    raw_interactions.append({"user_id": "", "movie_id": 1, "rating": 8.0})
    raw_interactions.append({"user_id": "syn_user_001", "movie_id": 999999, "rating": 9.0})

    return raw_movies, raw_interactions
