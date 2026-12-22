"""Typed domain models for the research recommendation subsystem."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CleanMovieRecord:
    """Cleaned, normalized, and feature-ready movie record."""

    movie_id: int
    title: str
    title_normalized: str
    release_year: int
    genres: tuple[str, ...]
    director: str
    cast: tuple[str, ...]
    franchise: str | None
    language: str
    runtime_minutes: float
    popularity: float
    vote_average: float
    popularity_scaled: float
    vote_scaled: float
    runtime_scaled: float
    is_released: bool


@dataclass(frozen=True)
class CleanInteractionRecord:
    """Cleaned user-movie interaction record."""

    user_id: str
    movie_id: int
    rating: float
    watched: bool
    rewatch_count: int
    timestamp_order: int


@dataclass(frozen=True)
class FeatureVector:
    """Sparse, L2-normalized feature representation for fast similarity computation."""

    movie_id: int
    weights: dict[str, float]
    norm: float


@dataclass(frozen=True)
class DataQualityReport:
    """Before-and-after dataset quality metrics and stage audit summary."""

    raw_movie_count: int
    quarantined_movie_count: int
    duplicates_removed: int
    clean_movie_count: int
    raw_interaction_count: int
    quarantined_interaction_count: int
    interaction_duplicates_removed: int
    clean_interaction_count: int
    missing_values_imputed: int
    outliers_clamped: int
    unreleased_filtered_count: int
    feature_vocabulary_size: int
    sparse_density_ratio: float
    completeness_before: float
    completeness_after: float


@dataclass(frozen=True)
class ScoredRecommendation:
    """Explainable recommendation result produced by the hybrid ranker."""

    movie_id: int
    title: str
    release_year: int
    genres: tuple[str, ...]
    final_score: float
    content_similarity: float
    collaborative_similarity: float
    quality_prior: float
    franchise_bonus: float
    reasons: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class BenchmarkMetrics:
    """Reproducible offline evaluation metrics for a recommendation run."""

    evaluated_users: int
    top_k: int
    precision_at_k: float
    recall_at_k: float
    ndcg_at_k: float
    map_at_k: float
    hit_rate_at_k: float
    catalog_coverage: float


@dataclass(frozen=True)
class PipelineRunSummary:
    """Complete execution summary including timings, quality report, and benchmarks."""

    dataset_origin: str
    seed: int
    stage_timings_ms: dict[str, float]
    total_runtime_ms: float
    quality_report: DataQualityReport
    benchmark_metrics: BenchmarkMetrics
    sample_recommendations: dict[str, list[dict[str, Any]]]
