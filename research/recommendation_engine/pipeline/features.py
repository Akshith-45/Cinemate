"""Stages 5 & 6: Feature extraction, TF-IDF weighting, and sparse vector optimization."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from research.recommendation_engine.models import CleanMovieRecord, FeatureVector


@dataclass(frozen=True)
class FeatureExtractionResult:
    vectors_by_id: dict[int, FeatureVector]
    vocabulary_size: int
    sparse_density_ratio: float


def _movie_tokens(movie: CleanMovieRecord) -> dict[str, float]:
    tokens: dict[str, float] = {}
    for g in movie.genres:
        tokens[f"genre:{g.lower()}"] = 1.6
    if movie.director and movie.director != "Unknown Director":
        tokens[f"director:{movie.director.lower()}"] = 1.4
    for actor in movie.cast:
        tokens[f"cast:{actor.lower()}"] = 1.1
    if movie.franchise:
        tokens[f"franchise:{movie.franchise.lower()}"] = 2.0
    if movie.language and movie.language != "unknown":
        tokens[f"lang:{movie.language}"] = 0.8
    decade = (movie.release_year // 10) * 10
    tokens[f"era:{decade}s"] = 0.6
    tokens["num:popularity"] = movie.popularity_scaled * 0.5
    tokens["num:vote"] = movie.vote_scaled * 0.5
    tokens["num:runtime"] = movie.runtime_scaled * 0.3
    return tokens


def build_sparse_feature_vectors(movies: list[CleanMovieRecord]) -> FeatureExtractionResult:
    """Transform normalized movies into TF-IDF-weighted, L2-normalized sparse vectors."""
    n_docs = len(movies)
    raw_token_maps = {m.movie_id: _movie_tokens(m) for m in movies}

    doc_freq: Counter[str] = Counter()
    for tmap in raw_token_maps.values():
        for tok in tmap:
            doc_freq[tok] += 1

    idf = {
        tok: (1.0 if tok.startswith("num:") else math.log((1.0 + n_docs) / (1.0 + df)) + 1.0)
        for tok, df in doc_freq.items()
    }

    vectors_by_id: dict[int, FeatureVector] = {}
    total_non_zero = 0

    for movie in movies:
        weighted: dict[str, float] = {}
        for tok, tf in raw_token_maps[movie.movie_id].items():
            w = tf * idf[tok]
            if w > 0.0:
                weighted[tok] = w
        norm = math.sqrt(sum(v * v for v in weighted.values())) or 1.0
        l2_weights = {tok: round(v / norm, 6) for tok, v in weighted.items()}
        total_non_zero += len(l2_weights)
        vectors_by_id[movie.movie_id] = FeatureVector(
            movie_id=movie.movie_id,
            weights=l2_weights,
            norm=1.0,
        )

    vocab_size = len(doc_freq)
    density = round(total_non_zero / max(1, n_docs * vocab_size), 6)
    return FeatureExtractionResult(
        vectors_by_id=vectors_by_id,
        vocabulary_size=vocab_size,
        sparse_density_ratio=density,
    )
