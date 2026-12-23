"""Pandas/SciPy/sklearn preprocessing, filtering, and feature-engineering package."""

from research.recommendation_engine.preprocessing.data_loader import (
    export_sample_datasets,
    inspect_dataframe,
    load_synthetic_dataframes,
)
from research.recommendation_engine.preprocessing.dataframe_pipeline import (
    DataframePreprocessingResult,
    run_dataframe_preprocessing,
)
from research.recommendation_engine.preprocessing.feature_engineering import (
    EngineeredFeatures,
    build_feature_pipeline,
    chronological_train_val_test_split,
)
from research.recommendation_engine.preprocessing.filtering import (
    FILTER_CATALOG,
    FilteringAudit,
    apply_all_collaborative_filters,
    exclude_already_interacted,
    filter_by_genre,
    filter_by_language,
    filter_content_candidates,
    filter_implicit_interactions,
    filter_item_based,
    filter_min_item_interactions,
    filter_min_user_interactions,
    filter_popularity,
    filter_rating_threshold,
    filter_sparse_interactions,
    filter_temporal_recency,
    filter_user_based,
    remove_duplicate_recommendations,
)

__all__ = [
    "FILTER_CATALOG",
    "DataframePreprocessingResult",
    "EngineeredFeatures",
    "FilteringAudit",
    "apply_all_collaborative_filters",
    "build_feature_pipeline",
    "chronological_train_val_test_split",
    "exclude_already_interacted",
    "export_sample_datasets",
    "filter_by_genre",
    "filter_by_language",
    "filter_content_candidates",
    "filter_implicit_interactions",
    "filter_item_based",
    "filter_min_item_interactions",
    "filter_min_user_interactions",
    "filter_popularity",
    "filter_rating_threshold",
    "filter_sparse_interactions",
    "filter_temporal_recency",
    "filter_user_based",
    "inspect_dataframe",
    "load_synthetic_dataframes",
    "remove_duplicate_recommendations",
    "run_dataframe_preprocessing",
]
