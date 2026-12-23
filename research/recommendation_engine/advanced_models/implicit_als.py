"""Implicit Alternating Least Squares (ALS) recommender (Phase 6)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


class ImplicitALSRecommender:
    """Hu-Koren-Volinsky Implicit ALS with confidence c_ui = 1 + alpha * r_ui."""

    def __init__(
        self,
        *,
        n_factors: int = 16,
        alpha: float = 15.0,
        reg: float = 0.1,
        n_iters: int = 12,
        positive_threshold: float = 1.0,
        seed: int = 42,
    ) -> None:
        self.n_factors = n_factors
        self.alpha = alpha
        self.reg = reg
        self.n_iters = n_iters
        self.positive_threshold = positive_threshold
        self.seed = seed
        self.X: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.Y: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)

    def fit(self, implicit_matrix: csr_matrix) -> "ImplicitALSRecommender":
        rng = np.random.default_rng(self.seed)
        n_users, n_items = implicit_matrix.shape
        dense = implicit_matrix.toarray().astype(np.float64)
        self.seen_mask = dense > 0.0

        if n_users == 0 or n_items == 0:
            self.X = np.empty((n_users, self.n_factors), dtype=np.float64)
            self.Y = np.empty((n_items, self.n_factors), dtype=np.float64)
            return self

        C = 1.0 + self.alpha * np.maximum(dense, 0.0)
        # Only entries meeting positive_threshold (>= 1.0) are positive preferences (P=1);
        # weak/negative explicit entries (e.g., 0.2) have P=0 with elevated confidence.
        P = (dense >= self.positive_threshold).astype(np.float64)

        self.X = rng.normal(0.0, 0.05, size=(n_users, self.n_factors))
        self.Y = rng.normal(0.0, 0.05, size=(n_items, self.n_factors))
        eye_f = self.reg * np.eye(self.n_factors, dtype=np.float64)

        for _ in range(self.n_iters):
            YtY = self.Y.T @ self.Y
            for u in range(n_users):
                cu = C[u]
                A = YtY + (self.Y.T * (cu - 1.0)) @ self.Y + eye_f
                b = self.Y.T @ (cu * P[u])
                self.X[u] = np.linalg.solve(A, b)

            XtX = self.X.T @ self.X
            for i in range(n_items):
                ci = C[:, i]
                A = XtX + (self.X.T * (ci - 1.0)) @ self.X + eye_f
                b = self.X.T @ (ci * P[:, i])
                self.Y[i] = np.linalg.solve(A, b)
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        if self.Y.size == 0 or user_idx < 0 or user_idx >= self.X.shape[0]:
            return np.zeros(self.Y.shape[0] if self.Y.ndim == 2 else 0, dtype=np.float64)
        return self.Y @ self.X[user_idx]

    def recommend(
        self,
        user_idx: int,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        scores = self.predict_user_scores(user_idx)
        if scores.size == 0:
            return []
        if exclude_item_indices is not None:
            seen = exclude_item_indices
        elif 0 <= user_idx < self.seen_mask.shape[0]:
            seen = set(np.where(self.seen_mask[user_idx])[0].tolist())
        else:
            seen = set()
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
