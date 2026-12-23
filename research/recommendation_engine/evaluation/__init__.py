"""Evaluation metrics and multi-model benchmarking package (Phase 9)."""

from research.recommendation_engine.evaluation.metrics import (
    catalog_coverage,
    f1_at_k,
    hit_rate_at_k,
    intra_list_diversity,
    mae,
    map_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    rmse,
)
from research.recommendation_engine.evaluation.model_comparison import run_model_comparison

__all__ = [
    "catalog_coverage",
    "f1_at_k",
    "hit_rate_at_k",
    "intra_list_diversity",
    "mae",
    "map_at_k",
    "ndcg_at_k",
    "precision_at_k",
    "recall_at_k",
    "rmse",
    "run_model_comparison",
]
