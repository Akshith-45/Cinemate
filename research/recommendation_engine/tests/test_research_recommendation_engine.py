"""Isolated test suite for the independent Recommendation Engine research subsystem."""

from __future__ import annotations

import pytest

from research.recommendation_engine.config import PipelineConfig
from research.recommendation_engine.engine.similarity import cosine_similarity_sparse, jaccard_similarity
from research.recommendation_engine.exceptions import ConfigurationError, SchemaValidationError
from research.recommendation_engine.models import FeatureVector
from research.recommendation_engine.pipeline.ingestion import ingest_and_validate
from research.recommendation_engine.runner import run_research_pipeline


def test_config_validation_rejects_invalid_values():
    with pytest.raises(ConfigurationError):
        PipelineConfig(num_synthetic_movies=3)
    with pytest.raises(ConfigurationError):
        PipelineConfig(diversity_lambda=1.5)
    with pytest.raises(ConfigurationError):
        PipelineConfig(content_weight=-0.1)


def test_ingestion_quarantines_malformed_records_and_fails_on_empty_catalog():
    res = ingest_and_validate(
        raw_movies=[
            {"movie_id": 1, "title": "Valid Film"},
            {"movie_id": "bad", "title": ""},
            {"movie_id": -2, "title": "Negative"},
        ],
        raw_interactions=[
            {"user_id": "u1", "movie_id": 1, "rating": 8.5},
            {"user_id": "", "movie_id": 1, "rating": 8.0},
        ],
    )
    assert len(res.valid_movies) == 1
    assert len(res.quarantined_movies) == 2
    assert len(res.valid_interactions) == 1
    assert len(res.quarantined_interactions) == 1

    with pytest.raises(SchemaValidationError):
        ingest_and_validate(raw_movies=[{"movie_id": "bad", "title": ""}], raw_interactions=[])


def test_similarity_math_properties():
    v1 = FeatureVector(movie_id=1, weights={"genre:sci-fi": 0.8, "era:2020s": 0.6}, norm=1.0)
    v2 = FeatureVector(movie_id=2, weights={"genre:sci-fi": 0.8, "era:2020s": 0.6}, norm=1.0)
    v3 = FeatureVector(movie_id=3, weights={"genre:comedy": 1.0}, norm=1.0)
    assert cosine_similarity_sparse(v1, v2) == pytest.approx(1.0, abs=1e-4)
    assert cosine_similarity_sparse(v1, v3) == 0.0
    assert jaccard_similarity(("Action", "Sci-Fi"), ("Sci-Fi", "Drama")) == pytest.approx(1 / 3, abs=1e-4)


def test_end_to_end_pipeline_is_reproducible_and_improves_quality():
    cfg = PipelineConfig(seed=42, num_synthetic_movies=120, num_synthetic_users=40, top_k=10)
    run_a = run_research_pipeline(cfg)
    run_b = run_research_pipeline(cfg)

    assert run_a.dataset_origin.startswith("SYNTHETIC_RESEARCH_DATASET")
    assert run_a.quality_report == run_b.quality_report
    assert run_a.benchmark_metrics == run_b.benchmark_metrics
    assert run_a.sample_recommendations == run_b.sample_recommendations

    qr = run_a.quality_report
    assert qr.quarantined_movie_count == 2
    assert qr.duplicates_removed == 2
    assert qr.clean_movie_count == 120
    assert qr.missing_values_imputed > 0
    assert qr.outliers_clamped > 0
    assert qr.completeness_after > qr.completeness_before
    assert qr.unreleased_filtered_count > 0

    bm = run_a.benchmark_metrics
    assert bm.evaluated_users > 0
    assert 0.0 <= bm.precision_at_k <= 1.0
    assert 0.0 <= bm.ndcg_at_k <= 1.0
    assert bm.catalog_coverage > 0.0
