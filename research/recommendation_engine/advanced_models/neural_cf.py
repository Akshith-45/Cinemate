"""Pure-NumPy Neural Collaborative Filtering: GMF, MLP, and NeuMF (Phase 6).

Provides three independently trainable and evaluable architectures:
- GMFRecommender: Generalized Matrix Factorization (element-wise product)
- MLPRecommender: 2-layer ReLU Multi-Layer Perceptron over concatenated embeddings
- NeuMFRecommender: Combined GMF + MLP fusion layer
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(np.clip(-x, -20.0, 20.0)))


def _relu(x: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, x)


def _sample_bce_pairs(
    dense: np.ndarray,
    rng: np.random.Generator,
    *,
    neg_ratio: int = 3,
    positive_threshold: float = 1.0,
) -> list[tuple[int, int, float]]:
    """Sample fresh positive/negative (u, i, y) pairs for one epoch."""
    n_users, n_items = dense.shape
    all_items = np.arange(n_items)
    pairs: list[tuple[int, int, float]] = []
    for u in range(n_users):
        pos = np.where(dense[u] >= positive_threshold)[0]
        neg = np.setdiff1d(all_items, np.where(dense[u] > 0.0)[0])
        for i in pos:
            pairs.append((u, int(i), 1.0))
            if len(neg) > 0:
                n_neg = min(neg_ratio, len(neg))
                sampled = rng.choice(neg, size=n_neg, replace=False)
                for j in sampled:
                    pairs.append((u, int(j), 0.0))
    rng.shuffle(pairs)
    return pairs


class _BaseNCFRecommender:
    """Shared recommendation ranking helper for GMF, MLP, and NeuMF."""

    def __init__(self) -> None:
        self.seen_mask: np.ndarray = np.empty((0, 0), dtype=bool)
        self.loss_history: list[float] = []

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        raise NotImplementedError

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


class GMFRecommender(_BaseNCFRecommender):
    """Generalized Matrix Factorization: sigma(h^T (p_u * q_i) + b)."""

    def __init__(
        self,
        *,
        n_factors: int = 12,
        lr: float = 0.05,
        reg: float = 0.002,
        n_epochs: int = 25,
        neg_ratio: int = 3,
        seed: int = 42,
    ) -> None:
        super().__init__()
        self.n_factors = n_factors
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.neg_ratio = neg_ratio
        self.seed = seed
        self.U: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.V: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.h: np.ndarray = np.empty(0, dtype=np.float64)
        self.b: float = 0.0

    def fit(self, implicit_matrix: csr_matrix) -> "GMFRecommender":
        rng = np.random.default_rng(self.seed)
        n_users, n_items = implicit_matrix.shape
        dense = implicit_matrix.toarray()
        self.seen_mask = dense > 0.0

        self.U = rng.normal(0.0, 0.2, size=(n_users, self.n_factors))
        self.V = rng.normal(0.0, 0.2, size=(n_items, self.n_factors))
        self.h = rng.normal(0.0, 0.2, size=(self.n_factors,))
        self.b = 0.0
        self.loss_history = []

        if n_users == 0 or n_items == 0:
            return self

        for _ in range(self.n_epochs):
            pairs = _sample_bce_pairs(dense, rng, neg_ratio=self.neg_ratio)
            if not pairs:
                break
            total_bce = 0.0
            for u, i, y in pairs:
                gmf_vec = self.U[u] * self.V[i]
                prob = float(_sigmoid(np.array(float(gmf_vec @ self.h + self.b))))
                prob_c = min(max(prob, 1e-7), 1.0 - 1e-7)
                total_bce += -(y * np.log(prob_c) + (1.0 - y) * np.log(1.0 - prob_c))

                d_logit = prob - y
                d_gmf = d_logit * self.h
                self.h -= self.lr * (d_logit * gmf_vec + self.reg * self.h)
                self.b -= self.lr * d_logit

                u_old = self.U[u].copy()
                v_old = self.V[i].copy()
                self.U[u] -= self.lr * (d_gmf * v_old + self.reg * u_old)
                self.V[i] -= self.lr * (d_gmf * u_old + self.reg * v_old)
            self.loss_history.append(round(total_bce / len(pairs), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        if self.V.size == 0:
            return np.empty(0, dtype=np.float64)
        if user_idx < 0 or user_idx >= self.U.shape[0]:
            return np.full(self.V.shape[0], 0.5, dtype=np.float64)
        gmf_all = self.U[user_idx][None, :] * self.V
        return _sigmoid(gmf_all @ self.h + self.b)


class MLPRecommender(_BaseNCFRecommender):
    """2-Layer ReLU MLP over concatenated user and item embeddings."""

    def __init__(
        self,
        *,
        emb_dim: int = 10,
        hidden_dim: int = 16,
        lr: float = 0.04,
        reg: float = 0.002,
        n_epochs: int = 25,
        neg_ratio: int = 3,
        seed: int = 42,
    ) -> None:
        super().__init__()
        self.emb_dim = emb_dim
        self.hidden_dim = hidden_dim
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.neg_ratio = neg_ratio
        self.seed = seed
        self.U: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.V: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.W1: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.b1: np.ndarray = np.empty(0, dtype=np.float64)
        self.W_out: np.ndarray = np.empty(0, dtype=np.float64)
        self.b_out: float = 0.0

    def fit(self, implicit_matrix: csr_matrix) -> "MLPRecommender":
        rng = np.random.default_rng(self.seed)
        n_users, n_items = implicit_matrix.shape
        dense = implicit_matrix.toarray()
        self.seen_mask = dense > 0.0

        self.U = rng.normal(0.0, 0.2, size=(n_users, self.emb_dim))
        self.V = rng.normal(0.0, 0.2, size=(n_items, self.emb_dim))
        w1_scale = np.sqrt(2.0 / max(1, 2 * self.emb_dim))
        self.W1 = rng.normal(0.0, w1_scale, size=(2 * self.emb_dim, self.hidden_dim))
        self.b1 = np.zeros(self.hidden_dim, dtype=np.float64)
        self.W_out = rng.normal(0.0, 0.2, size=(self.hidden_dim,))
        self.b_out = 0.0
        self.loss_history = []

        if n_users == 0 or n_items == 0:
            return self

        for _ in range(self.n_epochs):
            pairs = _sample_bce_pairs(dense, rng, neg_ratio=self.neg_ratio)
            if not pairs:
                break
            total_bce = 0.0
            for u, i, y in pairs:
                mlp_in = np.concatenate([self.U[u], self.V[i]])
                h1 = _relu(mlp_in @ self.W1 + self.b1)
                prob = float(_sigmoid(np.array(float(h1 @ self.W_out + self.b_out))))
                prob_c = min(max(prob, 1e-7), 1.0 - 1e-7)
                total_bce += -(y * np.log(prob_c) + (1.0 - y) * np.log(1.0 - prob_c))

                d_logit = prob - y
                d_h1 = d_logit * self.W_out
                d_z1 = d_h1 * (h1 > 0.0)
                d_in = d_z1 @ self.W1.T

                self.W_out -= self.lr * (d_logit * h1 + self.reg * self.W_out)
                self.b_out -= self.lr * d_logit
                self.W1 -= self.lr * (np.outer(mlp_in, d_z1) + self.reg * self.W1)
                self.b1 -= self.lr * d_z1
                self.U[u] -= self.lr * (d_in[: self.emb_dim] + self.reg * self.U[u])
                self.V[i] -= self.lr * (d_in[self.emb_dim :] + self.reg * self.V[i])
            self.loss_history.append(round(total_bce / len(pairs), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        if self.V.size == 0:
            return np.empty(0, dtype=np.float64)
        if user_idx < 0 or user_idx >= self.U.shape[0]:
            return np.full(self.V.shape[0], 0.5, dtype=np.float64)
        n_items = self.V.shape[0]
        u_rep = np.broadcast_to(self.U[user_idx], (n_items, self.emb_dim))
        mlp_in = np.concatenate([u_rep, self.V], axis=1)
        h1 = _relu(mlp_in @ self.W1 + self.b1)
        return _sigmoid(h1 @ self.W_out + self.b_out)


class NeuMFRecommender(_BaseNCFRecommender):
    """NeuMF combining Generalized Matrix Factorization (GMF) and a 2-layer MLP."""

    def __init__(
        self,
        *,
        gmf_dim: int = 8,
        mlp_dim: int = 8,
        hidden_dim: int = 16,
        lr: float = 0.04,
        reg: float = 0.002,
        n_epochs: int = 25,
        neg_ratio: int = 3,
        seed: int = 42,
    ) -> None:
        super().__init__()
        self.gmf_dim = gmf_dim
        self.mlp_dim = mlp_dim
        self.hidden_dim = hidden_dim
        self.lr = lr
        self.reg = reg
        self.n_epochs = n_epochs
        self.neg_ratio = neg_ratio
        self.seed = seed
        self.u_gmf: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.i_gmf: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.u_mlp: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.i_mlp: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.W1: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.b1: np.ndarray = np.empty(0, dtype=np.float64)
        self.W_out: np.ndarray = np.empty(0, dtype=np.float64)
        self.b_out: float = 0.0

    def _forward_pair(self, u: int, i: int) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
        gmf_vec = self.u_gmf[u] * self.i_gmf[i]
        mlp_in = np.concatenate([self.u_mlp[u], self.i_mlp[i]])
        h1 = _relu(mlp_in @ self.W1 + self.b1)
        neu_vec = np.concatenate([gmf_vec, h1])
        logit = float(neu_vec @ self.W_out + self.b_out)
        prob = float(_sigmoid(np.array(logit)))
        return prob, gmf_vec, h1, neu_vec

    def fit(self, implicit_matrix: csr_matrix) -> "NeuMFRecommender":
        rng = np.random.default_rng(self.seed)
        n_users, n_items = implicit_matrix.shape
        dense = implicit_matrix.toarray()
        self.seen_mask = dense > 0.0

        self.u_gmf = rng.normal(0.0, 0.2, size=(n_users, self.gmf_dim))
        self.i_gmf = rng.normal(0.0, 0.2, size=(n_items, self.gmf_dim))
        self.u_mlp = rng.normal(0.0, 0.2, size=(n_users, self.mlp_dim))
        self.i_mlp = rng.normal(0.0, 0.2, size=(n_items, self.mlp_dim))
        w1_scale = np.sqrt(2.0 / max(1, 2 * self.mlp_dim))
        self.W1 = rng.normal(0.0, w1_scale, size=(2 * self.mlp_dim, self.hidden_dim))
        self.b1 = np.zeros(self.hidden_dim, dtype=np.float64)
        self.W_out = rng.normal(0.0, 0.2, size=(self.gmf_dim + self.hidden_dim,))
        self.b_out = 0.0
        self.loss_history = []

        if n_users == 0 or n_items == 0:
            return self

        for _ in range(self.n_epochs):
            pairs = _sample_bce_pairs(dense, rng, neg_ratio=self.neg_ratio)
            if not pairs:
                break
            total_bce = 0.0
            for u, i, y in pairs:
                prob, gmf_vec, h1, neu_vec = self._forward_pair(u, i)
                prob_c = min(max(prob, 1e-7), 1.0 - 1e-7)
                total_bce += -(y * np.log(prob_c) + (1.0 - y) * np.log(1.0 - prob_c))

                d_logit = prob - y
                d_neu = d_logit * self.W_out
                d_gmf = d_neu[: self.gmf_dim]
                d_h1 = d_neu[self.gmf_dim :]
                d_z1 = d_h1 * (h1 > 0.0)

                mlp_in = np.concatenate([self.u_mlp[u], self.i_mlp[i]])
                d_mlp_in = d_z1 @ self.W1.T

                self.W_out -= self.lr * (d_logit * neu_vec + self.reg * self.W_out)
                self.b_out -= self.lr * d_logit
                self.W1 -= self.lr * (np.outer(mlp_in, d_z1) + self.reg * self.W1)
                self.b1 -= self.lr * d_z1

                ug = self.u_gmf[u].copy()
                ig = self.i_gmf[i].copy()
                self.u_gmf[u] -= self.lr * (d_gmf * ig + self.reg * ug)
                self.i_gmf[i] -= self.lr * (d_gmf * ug + self.reg * ig)

                self.u_mlp[u] -= self.lr * (d_mlp_in[: self.mlp_dim] + self.reg * self.u_mlp[u])
                self.i_mlp[i] -= self.lr * (d_mlp_in[self.mlp_dim :] + self.reg * self.i_mlp[i])
            self.loss_history.append(round(total_bce / len(pairs), 6))
        return self

    def predict_user_scores(self, user_idx: int) -> np.ndarray:
        n_items = self.i_gmf.shape[0]
        if n_items == 0:
            return np.empty(0, dtype=np.float64)
        if user_idx < 0 or user_idx >= self.u_gmf.shape[0]:
            return np.full(n_items, 0.5, dtype=np.float64)
        gmf_all = self.u_gmf[user_idx][None, :] * self.i_gmf
        u_rep = np.broadcast_to(self.u_mlp[user_idx], (n_items, self.mlp_dim))
        mlp_in = np.concatenate([u_rep, self.i_mlp], axis=1)
        h1 = _relu(mlp_in @ self.W1 + self.b1)
        neu_all = np.concatenate([gmf_all, h1], axis=1)
        return _sigmoid(neu_all @ self.W_out + self.b_out)


# Backward-compatible alias
NeuralCFRecommender = NeuMFRecommender
