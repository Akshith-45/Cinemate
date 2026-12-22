"""Independent data-engineering pipeline stages for the research recommendation engine."""

from research.recommendation_engine.pipeline.cleaning import clean_and_deduplicate
from research.recommendation_engine.pipeline.features import build_sparse_feature_vectors
from research.recommendation_engine.pipeline.ingestion import ingest_and_validate
from research.recommendation_engine.pipeline.normalization import normalize_and_standardize
from research.recommendation_engine.pipeline.quality import build_data_quality_report

__all__ = [
    "ingest_and_validate",
    "clean_and_deduplicate",
    "normalize_and_standardize",
    "build_sparse_feature_vectors",
    "build_data_quality_report",
]
