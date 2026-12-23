"""User-Based Collaborative Filtering with Cosine and Pearson similarity (Phase 5)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix

from research.recommendation_engine.collaborative_filtering.similarity import (
    cosine_similarity_matrix,
    pearson_similarity_matrix,
)


class UserBasedCF:
    """Mean-centered User-Based Collaborative Filtering with Top-K neighbourhood selection."""

    def __init__(self, *, metric: str = "pearson", n_neighbors: int = 15) -> None:
        if metric not in {"cosine", "pearson"}:
            raise ValueError("metric must be 'cosine' or 'pearson'")
        self.metric = metric
        self.n_neighbors = n_neighbors
        self.rating_dense: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.user_means: np.ndarray = np.empty(0, dtype=np.float64)
        self.global_mean: float = 7.0
        self.sim_matrix: np.ndarray = np.empty((0, 0), dtype=np.float64)

    def fit(self, rating_matrix: csr_matrix) -> "UserBasedCF":
        self.rating_dense = rating_matrix.toarray().astype(np.float64)
        mask = self.rating_dense > 0.0
        self.global_mean = float(self.rating_dense[mask].mean()) if mask.any() else 7.0
        counts = mask.sum(axis=1)
        sums = self.rating_dense.sum(axis=1)
        self.user_means = np.where(counts > 0, sums / np.maximum(counts, 1), self.global_mean)
        self.sim_matrix = (
            pearson_similarity_matrix(rating_matrix)
            if self.metric == "pearson"
            else cosine_similarity_matrix(rating_matrix)
        )
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        """Predict rating scores for all items for a given user index."""
        sims = self.sim_matrix[user_idx]
        # Select top-K positively similar neighbours who rated each item
        pos_idx = np.where(sims > 0.0)[0]
        if len(pos_idx) == 0:
            return np.full(self.rating_dense.shape[1], self.user_means[user_idx], dtype=np.float64)

        top_neighbors = pos_idx[np.argsort(sims[pos_idx])[::-1][: self.n_neighbors]]
        n_sims = sims[top_neighbors][:, None]  # (K, 1)
        n_ratings = self.rating_dense[top_neighbors]  # (K, I)
        n_rated_mask = n_ratings > 0.0
        n_centered = np.where(n_rated_mask, n_ratings - self.user_means[top_neighbors][:, None], 0.0)

        numer = (n_sims * n_centered).sum(axis=0)
        denom = (np.abs(n_sims) * n_rated_mask).sum(axis=0)
        preds = np.where(denom > 0.0, self.user_means[user_idx] + numer / np.maximum(denom, 1e-8), self.user_means[user_idx])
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
        seen = exclude_item_indices or set(np.where(self.rating_dense[user_idx] > 0.0)[0].tolist())
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
