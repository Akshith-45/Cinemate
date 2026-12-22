"""Stages 7 & 8: Before-and-after data-quality reporting and dataset optimization metrics."""

from __future__ import annotations

from typing import Any

from research.recommendation_engine.models import CleanMovieRecord, DataQualityReport
from research.recommendation_engine.pipeline.cleaning import CleaningResult
from research.recommendation_engine.pipeline.features import FeatureExtractionResult
from research.recommendation_engine.pipeline.ingestion import IngestionResult


_TRACKED_MOVIE_FIELDS: tuple[str, ...] = (
    "movie_id",
    "title",
    "release_year",
    "genres",
    "director",
    "cast",
    "language",
    "runtime_minutes",
    "popularity",
    "vote_average",
)


def _raw_completeness(raw_movies: list[dict[str, Any]]) -> float:
    if not raw_movies:
        return 0.0
    total_cells = len(raw_movies) * len(_TRACKED_MOVIE_FIELDS)
    present = 0
    for rec in raw_movies:
        if not isinstance(rec, dict):
            continue
        for field in _TRACKED_MOVIE_FIELDS:
            val = rec.get(field)
            if val is not None and val != "" and val != []:
                present += 1
    return round(present / total_cells, 4)


def build_data_quality_report(
    *,
    raw_movies: list[dict[str, Any]],
    raw_interactions: list[dict[str, Any]],
    ingestion: IngestionResult,
    cleaning: CleaningResult,
    normalized_movies: list[CleanMovieRecord],
    features: FeatureExtractionResult,
) -> DataQualityReport:
    """Compute before-and-after dataset dimensions, completeness, and sparsity metrics."""
    unreleased_count = sum(1 for m in normalized_movies if not m.is_released)
    return DataQualityReport(
        raw_movie_count=len(raw_movies),
        quarantined_movie_count=len(ingestion.quarantined_movies),
        duplicates_removed=cleaning.movie_duplicates_removed,
        clean_movie_count=len(normalized_movies),
        raw_interaction_count=len(raw_interactions),
        quarantined_interaction_count=len(ingestion.quarantined_interactions),
        interaction_duplicates_removed=cleaning.interaction_duplicates_removed + cleaning.orphan_interactions_removed,
        clean_interaction_count=len(cleaning.interactions),
        missing_values_imputed=cleaning.missing_values_imputed,
        outliers_clamped=cleaning.outliers_clamped,
        unreleased_filtered_count=unreleased_count,
        feature_vocabulary_size=features.vocabulary_size,
        sparse_density_ratio=features.sparse_density_ratio,
        completeness_before=_raw_completeness(raw_movies),
        completeness_after=1.0 if normalized_movies else 0.0,
    )
