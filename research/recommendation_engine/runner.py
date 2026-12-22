"""Independent CLI & programmatic runner for the Recommendation Engine research subsystem.

Usage (from CineMate/):
    python -m research.recommendation_engine.runner
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

from research.recommendation_engine.config import PipelineConfig
from research.recommendation_engine.engine.evaluator import evaluate_recommendations
from research.recommendation_engine.engine.ranker import recommend_for_user
from research.recommendation_engine.engine.similarity import build_item_cooccurrence_similarity
from research.recommendation_engine.models import PipelineRunSummary
from research.recommendation_engine.pipeline import (
    build_data_quality_report,
    build_sparse_feature_vectors,
    clean_and_deduplicate,
    ingest_and_validate,
    normalize_and_standardize,
)
from research.recommendation_engine.synthetic_data import generate_synthetic_dataset

logger = logging.getLogger("research.recommendation_engine")


def run_research_pipeline(
    config: PipelineConfig | None = None,
    *,
    write_report_path: Path | None = None,
) -> PipelineRunSummary:
    """Execute all 11 research pipeline stages on reproducible synthetic data."""
    cfg = config or PipelineConfig()
    timings: dict[str, float] = {}
    t_total_start = time.perf_counter()

    # Stage 0: Synthetic data generation
    t0 = time.perf_counter()
    raw_movies, raw_interactions = generate_synthetic_dataset(
        num_movies=cfg.num_synthetic_movies,
        num_users=cfg.num_synthetic_users,
        seed=cfg.seed,
        reference_year=cfg.reference_year,
    )
    timings["0_synthetic_generation"] = round((time.perf_counter() - t0) * 1000, 3)

    # Stage 1: Ingestion & schema validation
    t1 = time.perf_counter()
    ingestion = ingest_and_validate(raw_movies, raw_interactions)
    timings["1_ingestion_validation"] = round((time.perf_counter() - t1) * 1000, 3)

    # Stages 2-3: Cleaning, deduplication & missing-value imputation
    t2 = time.perf_counter()
    cleaning = clean_and_deduplicate(
        ingestion.valid_movies,
        ingestion.valid_interactions,
        reference_year=cfg.reference_year,
    )
    timings["2_3_cleaning_imputation"] = round((time.perf_counter() - t2) * 1000, 3)

    # Stage 4: Normalization & standardization
    t4 = time.perf_counter()
    norm_movies, norm_interactions = normalize_and_standardize(
        cleaning.movies,
        cleaning.interactions,
        reference_year=cfg.reference_year,
    )
    timings["4_normalization"] = round((time.perf_counter() - t4) * 1000, 3)

    # Stages 5-6: Feature extraction & sparse optimization
    t5 = time.perf_counter()
    features = build_sparse_feature_vectors(norm_movies)
    timings["5_6_feature_engineering"] = round((time.perf_counter() - t5) * 1000, 3)

    # Stages 7-8: Data-quality report
    t7 = time.perf_counter()
    quality = build_data_quality_report(
        raw_movies=raw_movies,
        raw_interactions=raw_interactions,
        ingestion=ingestion,
        cleaning=cleaning,
        normalized_movies=norm_movies,
        features=features,
    )
    timings["7_8_quality_reporting"] = round((time.perf_counter() - t7) * 1000, 3)

    # Stage 9: Collaborative similarity computation
    t9 = time.perf_counter()
    movies_by_id = {m.movie_id: m for m in norm_movies}
    collab_sim = build_item_cooccurrence_similarity(norm_interactions)
    timings["9_similarity_computation"] = round((time.perf_counter() - t9) * 1000, 3)

    # Stage 10: Sample scoring & ranking
    t10 = time.perf_counter()
    sample_users = sorted({i.user_id for i in norm_interactions})[:2]
    sample_recs = {}
    for uid in sample_users:
        u_inters = [i for i in norm_interactions if i.user_id == uid]
        recs = recommend_for_user(
            uid,
            movies_by_id=movies_by_id,
            vectors_by_id=features.vectors_by_id,
            user_interactions=u_inters,
            item_collab_sim=collab_sim,
            config=cfg,
            top_k=5,
        )
        sample_recs[uid] = [asdict(r) for r in recs]
    timings["10_scoring_ranking"] = round((time.perf_counter() - t10) * 1000, 3)

    # Stage 11: Evaluation & benchmarking
    t11 = time.perf_counter()
    benchmarks = evaluate_recommendations(
        movies_by_id=movies_by_id,
        vectors_by_id=features.vectors_by_id,
        interactions=norm_interactions,
        config=cfg,
    )
    timings["11_evaluation_benchmark"] = round((time.perf_counter() - t11) * 1000, 3)

    summary = PipelineRunSummary(
        dataset_origin="SYNTHETIC_RESEARCH_DATASET (isolated from live CineMate MongoDB)",
        seed=cfg.seed,
        stage_timings_ms=timings,
        total_runtime_ms=round((time.perf_counter() - t_total_start) * 1000, 3),
        quality_report=quality,
        benchmark_metrics=benchmarks,
        sample_recommendations=sample_recs,
    )

    if write_report_path is not None:
        write_report_path.parent.mkdir(parents=True, exist_ok=True)
        write_report_path.write_text(json.dumps(asdict(summary), indent=2), encoding="utf-8")

    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    result = run_research_pipeline()
    print(json.dumps(asdict(result), indent=2))
