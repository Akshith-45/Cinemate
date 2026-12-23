"""Biased Matrix Factorization trained via Stochastic Gradient Descent (Phase 6)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


class BiasedMatrixFactorization:
    """SGD-trained Matrix Factorization with user/item biases and L2 regularization."""

    def __init__(
        self,
        *,
        n_factors: int = 16,
        lr: float = 0.015,
        reg: float = 0.05,
        n_epochs: int = 25,
        seed: int = 42,
    ) -> None:
        self.n_factors = n_factors
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.seed = seed
        self.global_mean: float = 7.0
        self.user_bias: np.ndarray = np.empty(0, dtype=np.float64)
        self.item_bias: np.ndarray = np.empty(0, dtype=np.float64)
        self.P: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.Q: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)
        self.loss_history: list[float] = []

    def fit(self, rating_matrix: csr_matrix) -> "BiasedMatrixFactorization":
        rng = np.random.default_rng(self.seed)
        n_users, n_items = rating_matrix.shape
        coo = rating_matrix.tocoo()
        self.seen_mask = rating_matrix.toarray() > 0.0
        self.global_mean = float(coo.data.mean()) if len(coo.data) > 0 else 7.0

        self.user_bias = np.zeros(n_users, dtype=np.float64)
        self.item_bias = np.zeros(n_items, dtype=np.float64)
        self.P = rng.normal(0.0, 0.1, size=(n_users, self.n_factors))
        self.Q = rng.normal(0.0, 0.1, size=(n_items, self.n_factors))
        self.loss_history = []

        if len(coo.data) == 0:
            return self

        indices = np.arange(len(coo.data))
        for _ in range(self.n_epochs):
            rng.shuffle(indices)
            sq_err = 0.0
            for idx in indices:
                u = int(coo.row[idx])
                i = int(coo.col[idx])
                r = float(coo.data[idx])
                pred = self.global_mean + self.user_bias[u] + self.item_bias[i] + float(self.P[u] @ self.Q[i])
                err = r - pred
                sq_err += err * err

                self.user_bias[u] += self.lr * (err - self.reg * self.user_bias[u])
                self.item_bias[i] += self.lr * (err - self.reg * self.item_bias[i])
                p_u = self.P[u].copy()
                q_i = self.Q[i].copy()
                self.P[u] += self.lr * (err * q_i - self.reg * p_u)
                self.Q[i] += self.lr * (err * p_u - self.reg * q_i)
            self.loss_history.append(round(float(np.sqrt(sq_err / len(coo.data))), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        scores = self.global_mean + self.user_bias[user_idx] + self.item_bias + (self.Q @ self.P[user_idx])
        return np.clip(scores, 1.0, 10.0)

    def predict_rating(self, user_idx: int, item_idx: int) -> float:
        score = self.global_mean + self.user_bias[user_idx] + self.item_bias[item_idx] + float(self.P[user_idx] @ self.Q[item_idx])
        return float(np.clip(score, 1.0, 10.0))

    def recommend(
        self,
        user_idx: int,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        scores = self.predict_user_scores(user_idx)
        seen = exclude_item_indices or set(np.where(self.seen_mask[user_idx])[0].tolist())
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
