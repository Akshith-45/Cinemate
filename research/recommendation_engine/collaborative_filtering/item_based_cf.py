"""Baseline-centred Item-Based Collaborative Filtering (Phase 5)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix

from research.recommendation_engine.collaborative_filtering.similarity import (
    adjusted_cosine_item_similarity,
    cosine_similarity_matrix,
)


class ItemBasedCF:
    """Item-Based CF with Adjusted Cosine similarity and baseline-centred predictions."""

    def __init__(
        self,
        *,
        metric: str = "adjusted_cosine",
        n_neighbors: int = 15,
        min_overlap: int = 1,
        significance_threshold: int = 5,
    ) -> None:
        if metric not in {"adjusted_cosine", "cosine"}:
            raise ValueError("metric must be 'adjusted_cosine' or 'cosine'")
        self.metric = metric
        self.n_neighbors = n_neighbors
        self.min_overlap = min_overlap
        self.significance_threshold = significance_threshold
        self.rating_dense: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.global_mean: float = 7.0
        self.user_biases: np.ndarray = np.empty(0, dtype=np.float64)
        self.item_biases: np.ndarray = np.empty(0, dtype=np.float64)
        self.item_sim_matrix: np.ndarray = np.empty((0, 0), dtype=np.float64)

    def fit(self, rating_matrix: csr_matrix) -> "ItemBasedCF":
        self.rating_dense = rating_matrix.toarray().astype(np.float64)
        n_users, n_items = self.rating_dense.shape
        mask = self.rating_dense > 0.0
        self.global_mean = float(self.rating_dense[mask].mean()) if mask.any() else 7.0

        # Regularized user and item baselines: b_u, b_i
        item_counts = mask.sum(axis=0)
        item_sums = np.where(mask, self.rating_dense - self.global_mean, 0.0).sum(axis=0)
        self.item_biases = np.where(item_counts > 0, item_sums / (item_counts + 5.0), 0.0)

        user_counts = mask.sum(axis=1)
        b_i_mat = self.item_biases[None, :]
        user_sums = np.where(mask, self.rating_dense - self.global_mean - b_i_mat, 0.0).sum(axis=1)
        self.user_biases = np.where(user_counts > 0, user_sums / (user_counts + 5.0), 0.0)

        self.item_sim_matrix = (
            adjusted_cosine_item_similarity(
                rating_matrix,
                min_overlap=self.min_overlap,
                significance_threshold=self.significance_threshold,
            )
            if self.metric == "adjusted_cosine"
            else cosine_similarity_matrix(rating_matrix.T.tocsr())
        )
        return self

    def _baseline_row(self, user_idx: int) -> np.ndarray:
        if user_idx < 0 or user_idx >= len(self.user_biases):
            return np.clip(self.global_mean + self.item_biases, 1.0, 10.0)
        return np.clip(self.global_mean + self.user_biases[user_idx] + self.item_biases, 1.0, 10.0)

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        n_items = self.rating_dense.shape[1]
        if n_items == 0:
            return np.empty(0, dtype=np.float64)
        baselines = self._baseline_row(user_idx)
        if user_idx < 0 or user_idx >= self.rating_dense.shape[0]:
            return baselines

        user_ratings = self.rating_dense[user_idx]
        rated_items = np.where(user_ratings > 0.0)[0]
        if len(rated_items) == 0:
            return baselines

        # Baseline-centred residuals for rated items
        residuals = user_ratings[rated_items] - baselines[rated_items]
        sim_sub = self.item_sim_matrix[:, rated_items]
        pos_sim = np.maximum(sim_sub, 0.0)

        if pos_sim.shape[1] > self.n_neighbors:
            kth = np.partition(pos_sim, -self.n_neighbors, axis=1)[:, -self.n_neighbors][:, None]
            pos_sim = np.where(pos_sim >= kth, pos_sim, 0.0)

        numer = pos_sim @ residuals
        denom = pos_sim.sum(axis=1)
        preds = np.where(denom > 1e-12, baselines + numer / np.maximum(denom, 1e-12), baselines)
        return np.clip(preds, 1.0, 10.0)

    def predict_rating(self, user_idx: int, item_idx: int) -> float:
        return float(self.predict_user_scores(user_idx)[item_idx])

    def recommend(
        self,
        user_idx: int,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        scores = self.predict_user_scores(user_idx)
        if exclude_item_indices is not None:
            seen = exclude_item_indices
        elif 0 <= user_idx < self.rating_dense.shape[0]:
            seen = set(np.where(self.rating_dense[user_idx] > 0.0)[0].tolist())
        else:
            seen = set()
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
