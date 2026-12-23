"""Ranking, rating-prediction, coverage, and diversity evaluation metrics (Phase 9)."""

from __future__ import annotations

import math
import numpy as np


def precision_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    if k <= 0:
        return 0.0
    top = recommended[:k]
    return sum(1 for item in top if item in relevant) / k


def recall_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    if not relevant or k <= 0:
        return 0.0
    top = recommended[:k]
    return sum(1 for item in top if item in relevant) / len(relevant)


def f1_at_k(prec: float, rec: float) -> float:
    if prec + rec <= 0.0:
        return 0.0
    return 2.0 * prec * rec / (prec + rec)


def hit_rate_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    return 1.0 if any(item in relevant for item in recommended[:k]) else 0.0


def map_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    if not relevant or k <= 0:
        return 0.0
    hits = 0
    ap_sum = 0.0
    for rank, item in enumerate(recommended[:k], start=1):
        if item in relevant:
            hits += 1
            ap_sum += hits / rank
    return ap_sum / min(len(relevant), k)


def ndcg_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    if not relevant or k <= 0:
        return 0.0
    dcg = 0.0
    for rank, item in enumerate(recommended[:k], start=1):
        if item in relevant:
            dcg += 1.0 / math.log2(rank + 1)
    ideal_hits = min(k, len(relevant))
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def rmse(y_true: list[float], y_pred: list[float]) -> float | None:
    if not y_true:
        return None
    arr_t = np.asarray(y_true, dtype=np.float64)
    arr_p = np.asarray(y_pred, dtype=np.float64)
    return round(float(np.sqrt(np.mean((arr_t - arr_p) ** 2))), 4)


def mae(y_true: list[float], y_pred: list[float]) -> float | None:
    if not y_true:
        return None
    arr_t = np.asarray(y_true, dtype=np.float64)
    arr_p = np.asarray(y_pred, dtype=np.float64)
    return round(float(np.mean(np.abs(arr_t - arr_p))), 4)


def catalog_coverage(all_recommended_items: set[int], total_released_items: int) -> float:
    if total_released_items <= 0:
        return 0.0
    return round(len(all_recommended_items) / total_released_items, 4)


def intra_list_diversity(recommended_indices: list[int], item_sim_matrix: np.ndarray) -> float:
    """Average pairwise dissimilarity (1 - cosine_sim) across a user's Top-K list."""
    n = len(recommended_indices)
    if n < 2 or item_sim_matrix.size == 0:
        return 0.0
    dissims: list[float] = []
    for i in range(n):
        for j in range(i + 1, n):
            sim = float(item_sim_matrix[recommended_indices[i], recommended_indices[j]])
            dissims.append(max(0.0, 1.0 - sim))
    return round(sum(dissims) / len(dissims), 4) if dissims else 0.0
