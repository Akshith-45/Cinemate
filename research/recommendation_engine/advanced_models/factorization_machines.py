"""2-Way Factorization Machine trained via SGD on user/item/content features (Phase 6)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


class FactorizationMachineRecommender:
    """Factorization Machine combining user one-hot, item one-hot, and item side features."""

    def __init__(
        self,
        *,
        n_factors: int = 12,
        lr: float = 0.01,
        reg: float = 0.02,
        n_epochs: int = 20,
        seed: int = 42,
    ) -> None:
        self.n_factors = n_factors
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.seed = seed
        self.w0: float = 7.0
        self.w: np.ndarray = np.empty(0, dtype=np.float64)
        self.V: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.n_users: int = 0
        self.n_items: int = 0
        self.item_features_dense: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)
        self.loss_history: list[float] = []

    def _build_feature_vector(self, user_idx: int, item_idx: int) -> np.ndarray:
        feat_dim = self.n_users + self.n_items + self.item_features_dense.shape[1]
        x = np.zeros(feat_dim, dtype=np.float64)
        x[user_idx] = 1.0
        x[self.n_users + item_idx] = 1.0
        if self.item_features_dense.shape[1] > 0:
            x[self.n_users + self.n_items :] = self.item_features_dense[item_idx]
        return x

    def _predict_vec(self, x: np.ndarray) -> float:
        linear = self.w0 + float(x @ self.w)
        vx = x @ self.V
        v2x2 = (x * x) @ (self.V * self.V)
        pair = 0.5 * float(np.sum(vx * vx - v2x2))
        return linear + pair

    def fit(self, rating_matrix: csr_matrix, item_feature_matrix: csr_matrix) -> "FactorizationMachineRecommender":
        rng = np.random.default_rng(self.seed)
        self.loss_history = []
        self.n_users, self.n_items = rating_matrix.shape
        self.seen_mask = rating_matrix.toarray() > 0.0
        self.item_features_dense = item_feature_matrix.toarray().astype(np.float64)

        # Normalize side features row-wise so SGD stays numerically stable
        norms = np.linalg.norm(self.item_features_dense, axis=1, keepdims=True)
        norms = np.where(norms == 0.0, 1.0, norms)
        self.item_features_dense = self.item_features_dense / norms

        feat_dim = self.n_users + self.n_items + self.item_features_dense.shape[1]
        coo = rating_matrix.tocoo()
        self.w0 = float(coo.data.mean()) if len(coo.data) > 0 else 7.0
        self.w = np.zeros(feat_dim, dtype=np.float64)
        self.V = rng.normal(0.0, 0.05, size=(feat_dim, self.n_factors))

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
                x = self._build_feature_vector(u, i)
                nz = np.where(x != 0.0)[0]
                x_nz = x[nz]
                vx = x_nz @ self.V[nz]
                pair = 0.5 * float(np.sum(vx * vx - (x_nz * x_nz) @ (self.V[nz] * self.V[nz])))
                pred = self.w0 + float(x_nz @ self.w[nz]) + pair
                raw_err = pred - r
                sq_err += raw_err * raw_err
                err = np.clip(raw_err, -5.0, 5.0)

                self.w0 -= self.lr * err
                self.w[nz] -= self.lr * (err * x_nz + self.reg * self.w[nz])
                grad_v = x_nz[:, None] * (vx[None, :] - x_nz[:, None] * self.V[nz])
                self.V[nz] -= self.lr * (err * grad_v + self.reg * self.V[nz])
            self.loss_history.append(round(float(np.sqrt(sq_err / len(coo.data))), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        scores = np.zeros(self.n_items, dtype=np.float64)
        for item_idx in range(self.n_items):
            scores[item_idx] = self._predict_vec(self._build_feature_vector(user_idx, item_idx))
        return np.clip(scores, 1.0, 10.0)

    def predict_rating(self, user_idx: int, item_idx: int) -> float:
        return float(np.clip(self._predict_vec(self._build_feature_vector(user_idx, item_idx)), 1.0, 10.0))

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
