"""Truncated Singular Value Decomposition (SVD) recommender (Phase 6)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds


class TruncatedSVDRecommender:
    """Low-rank Truncated SVD on mean-centered user-item rating matrix."""

    def __init__(self, *, n_factors: int = 16) -> None:
        self.n_factors = n_factors
        self.reconstructed: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)

    def fit(self, rating_matrix: csr_matrix) -> "TruncatedSVDRecommender":
        dense = rating_matrix.toarray().astype(np.float64)
        self.seen_mask = dense > 0.0
        counts = np.maximum(self.seen_mask.sum(axis=1, keepdims=True), 1)
        user_means = (dense * self.seen_mask).sum(axis=1, keepdims=True) / counts
        global_mean = float(dense[self.seen_mask].mean()) if self.seen_mask.any() else 7.0
        user_means = np.where(self.seen_mask.sum(axis=1, keepdims=True) > 0, user_means, global_mean)

        centered = np.where(self.seen_mask, dense - user_means, 0.0)
        k = max(1, min(self.n_factors, min(centered.shape) - 1))
        if k < 1 or np.allclose(centered, 0.0):
            self.reconstructed = np.clip(np.broadcast_to(user_means, dense.shape).copy(), 1.0, 10.0)
            return self

        try:
            u, s, vt = svds(centered, k=k)
        except Exception:
            self.reconstructed = np.clip(np.broadcast_to(user_means, dense.shape).copy(), 1.0, 10.0)
            return self
        # svds returns singular values in ascending order; reverse for clarity
        idx = np.argsort(s)[::-1]
        u = u[:, idx]
        s = s[idx]
        vt = vt[idx, :]
        self.reconstructed = np.clip((u * s) @ vt + user_means, 1.0, 10.0)
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        return self.reconstructed[user_idx]

    def predict_rating(self, user_idx: int, item_idx: int) -> float:
        return float(self.reconstructed[user_idx, item_idx])

    def recommend(
        self,
        user_idx: int,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        scores = self.reconstructed[user_idx]
        seen = exclude_item_indices or set(np.where(self.seen_mask[user_idx])[0].tolist())
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
