"""Bayesian Personalized Ranking (BPR) pairwise ranking recommender (Phase 6)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


class BPRRecommender:
    """Pairwise BPR-MF optimized on (user, positive_item, negative_item) triplets."""

    def __init__(
        self,
        *,
        n_factors: int = 16,
        lr: float = 0.02,
        reg: float = 0.01,
        n_epochs: int = 30,
        seed: int = 42,
    ) -> None:
        self.n_factors = n_factors
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.seed = seed
        self.U: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.V: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.item_bias: np.ndarray = np.empty(0, dtype=np.float64)
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)
        self.loss_history: list[float] = []

    def fit(self, implicit_matrix: csr_matrix) -> "BPRRecommender":
        rng = np.random.default_rng(self.seed)
        self.loss_history = []
        n_users, n_items = implicit_matrix.shape
        dense = implicit_matrix.toarray()
        self.seen_mask = dense > 0.0

        self.U = rng.normal(0.0, 0.1, size=(n_users, self.n_factors))
        self.V = rng.normal(0.0, 0.1, size=(n_items, self.n_factors))
        self.item_bias = np.zeros(n_items, dtype=np.float64)

        user_pos = [np.where(dense[u] >= 1.0)[0] for u in range(n_users)]
        all_items = np.arange(n_items)
        user_neg = [np.setdiff1d(all_items, np.where(dense[u] > 0.0)[0]) for u in range(n_users)]

        valid_users = [u for u in range(n_users) if len(user_pos[u]) > 0 and len(user_neg[u]) > 0]
        if not valid_users:
            return self

        samples_per_epoch = sum(len(user_pos[u]) for u in valid_users) * 2
        for _ in range(self.n_epochs):
            epoch_loss = 0.0
            for _ in range(samples_per_epoch):
                u = int(valid_users[rng.integers(0, len(valid_users))])
                i = int(user_pos[u][rng.integers(0, len(user_pos[u]))])
                j = int(user_neg[u][rng.integers(0, len(user_neg[u]))])

                x_uij = (self.item_bias[i] - self.item_bias[j]) + float(self.U[u] @ (self.V[i] - self.V[j]))
                # sigmoid(-x_uij) and -log(sigmoid(x_uij)) = log(1 + exp(-x_uij))
                clipped_x = float(np.clip(x_uij, -20.0, 20.0))
                grad_sig = 1.0 / (1.0 + np.exp(clipped_x))
                epoch_loss += float(np.log1p(np.exp(-clipped_x)))

                u_vec = self.U[u].copy()
                vi_vec = self.V[i].copy()
                vj_vec = self.V[j].copy()

                self.item_bias[i] += self.lr * (grad_sig - self.reg * self.item_bias[i])
                self.item_bias[j] += self.lr * (-grad_sig - self.reg * self.item_bias[j])
                self.U[u] += self.lr * (grad_sig * (vi_vec - vj_vec) - self.reg * u_vec)
                self.V[i] += self.lr * (grad_sig * u_vec - self.reg * vi_vec)
                self.V[j] += self.lr * (-grad_sig * u_vec - self.reg * vj_vec)
            self.loss_history.append(round(epoch_loss / max(samples_per_epoch, 1), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        return self.item_bias + (self.V @ self.U[user_idx])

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
