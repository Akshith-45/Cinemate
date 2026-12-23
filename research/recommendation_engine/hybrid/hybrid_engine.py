"""Hybrid Recommendation Engine combining CF, MF, Content, and Train-Only Popularity."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from research.recommendation_engine.advanced_models.matrix_factorization import BiasedMatrixFactorization
from research.recommendation_engine.collaborative_filtering.item_based_cf import ItemBasedCF
from research.recommendation_engine.collaborative_filtering.user_based_cf import UserBasedCF
from research.recommendation_engine.content_based.tfidf_recommender import TfidfContentRecommender


def _minmax(arr: np.ndarray) -> np.ndarray:
    """Normalize scores to [0, 1], handling constant or zero ranges safely."""
    if arr.size == 0:
        return arr
    lo = float(arr.min())
    hi = float(arr.max())
    if hi - lo < 1e-9:
        return np.zeros_like(arr, dtype=np.float64) if abs(hi) < 1e-9 else np.full_like(arr, 0.5, dtype=np.float64)
    return (arr - lo) / (hi - lo)


def compute_train_popularity_scores(train_rating_matrix: csr_matrix, *, smoothing: float = 5.0) -> np.ndarray:
    """Compute Bayesian-smoothed popularity + rating prior strictly from training interactions."""
    dense = train_rating_matrix.toarray().astype(np.float64)
    if dense.size == 0:
        return np.empty(0, dtype=np.float64)
    mask = dense > 0.0
    global_mean = float(dense[mask].mean()) if mask.any() else 7.0
    counts = mask.sum(axis=0).astype(np.float64)
    sums = dense.sum(axis=0)
    bayes_rating = (smoothing * global_mean + sums) / (smoothing + counts)
    freq_signal = np.log1p(counts)
    combined = 0.5 * _minmax(bayes_rating) + 0.5 * _minmax(freq_signal)
    return _minmax(combined)


@dataclass(frozen=True)
class HybridWeights:
    user_cf: float = 0.20
    item_cf: float = 0.20
    mf: float = 0.25
    content: float = 0.25
    popularity: float = 0.10


@dataclass(frozen=True)
class HybridComponentBreakdown:
    movie_id: int
    title: str
    final_score: float
    user_cf_score: float
    item_cf_score: float
    mf_score: float
    content_score: float
    popularity_score: float


class HybridRecommender:
    """Confidence-aware, diversity-reranked Hybrid Engine with inspectable score components."""

    def __init__(
        self,
        *,
        user_cf: UserBasedCF,
        item_cf: ItemBasedCF,
        mf_model: BiasedMatrixFactorization,
        content_model: TfidfContentRecommender,
        train_rating_matrix: csr_matrix,
        movies_df: pd.DataFrame,
        movie_to_idx: dict[int, int],
        idx_to_movie: dict[int, int],
        weights: HybridWeights | None = None,
        diversity_lambda: float = 0.85,
    ) -> None:
        self.user_cf = user_cf
        self.item_cf = item_cf
        self.mf_model = mf_model
        self.content_model = content_model
        self.movies_df = (
            movies_df.set_index("movie_id")
            .loc[[idx_to_movie[i] for i in range(len(idx_to_movie))]]
            .reset_index()
        )
        self.movie_to_idx = movie_to_idx
        self.idx_to_movie = idx_to_movie
        self.weights = weights or HybridWeights()
        self.diversity_lambda = diversity_lambda

        # Leak-free popularity prior computed strictly from training interactions
        self.popularity_prior = compute_train_popularity_scores(train_rating_matrix)
        self.released_mask = self.movies_df["is_released"].to_numpy(dtype=bool)

    def score_user_components(
        self,
        user_idx: int | None,
        user_interactions: pd.DataFrame,
    ) -> dict[str, np.ndarray]:
        n_items = len(self.idx_to_movie)
        if user_idx is None or user_interactions.empty:
            zeros = np.zeros(n_items, dtype=np.float64)
            content_scores = (
                _minmax(self.content_model.predict_user_scores(user_interactions))
                if not user_interactions.empty
                else zeros
            )
            return {
                "user_cf": zeros,
                "item_cf": zeros,
                "mf": zeros,
                "content": content_scores,
                "popularity": self.popularity_prior,
                "confidence": np.array([0.0]),
            }

        confidence = min(1.0, len(user_interactions) / 10.0)
        u_scores = _minmax(self.user_cf.predict_user_scores(user_idx))
        i_scores = _minmax(self.item_cf.predict_user_scores(user_idx))
        m_scores = _minmax(self.mf_model.predict_user_scores(user_idx))
        c_scores = _minmax(self.content_model.predict_user_scores(user_interactions))
        p_scores = self.popularity_prior

        return {
            "user_cf": u_scores,
            "item_cf": i_scores,
            "mf": m_scores,
            "content": c_scores,
            "popularity": p_scores,
            "confidence": np.array([confidence]),
        }

    def recommend_with_breakdown(
        self,
        user_idx: int | None,
        user_interactions: pd.DataFrame,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[HybridComponentBreakdown]:
        comps = self.score_user_components(user_idx, user_interactions)
        conf = float(comps["confidence"][0])
        w = self.weights
        cf_scale = conf
        pop_w = w.popularity + (1.0 - cf_scale) * (w.user_cf + w.item_cf + w.mf) * 0.5
        raw_total = (
            cf_scale * (w.user_cf * comps["user_cf"] + w.item_cf * comps["item_cf"] + w.mf * comps["mf"])
            + w.content * comps["content"]
            + pop_w * comps["popularity"]
        )

        seen = exclude_item_indices or set()
        pool = [
            idx
            for idx in np.argsort(raw_total)[::-1]
            if int(idx) not in seen and bool(self.released_mask[int(idx)])
        ][: max(top_k * 3, 25)]

        selected: list[int] = []
        remaining = list(pool)
        sim_mat = self.content_model.item_sim_matrix
        while remaining and len(selected) < top_k:
            if not selected or self.diversity_lambda >= 1.0:
                selected.append(remaining.pop(0))
                continue
            best_idx = remaining[0]
            best_mmr = -1e9
            for cand in remaining:
                max_sim = max(float(sim_mat[cand, s]) for s in selected) if sim_mat.size else 0.0
                mmr = self.diversity_lambda * float(raw_total[cand]) - (1.0 - self.diversity_lambda) * max_sim
                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = cand
            remaining.remove(best_idx)
            selected.append(best_idx)

        results: list[HybridComponentBreakdown] = []
        for idx in selected:
            row = self.movies_df.iloc[int(idx)]
            results.append(
                HybridComponentBreakdown(
                    movie_id=int(row["movie_id"]),
                    title=str(row["title"]),
                    final_score=round(float(raw_total[int(idx)]), 6),
                    user_cf_score=round(float(comps["user_cf"][int(idx)]), 6),
                    item_cf_score=round(float(comps["item_cf"][int(idx)]), 6),
                    mf_score=round(float(comps["mf"][int(idx)]), 6),
                    content_score=round(float(comps["content"][int(idx)]), 6),
                    popularity_score=round(float(comps["popularity"][int(idx)]), 6),
                )
            )
        return results

    def recommend(
        self,
        user_idx: int | None,
        user_interactions: pd.DataFrame,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        breakdown = self.recommend_with_breakdown(
            user_idx,
            user_interactions,
            top_k=top_k,
            exclude_item_indices=exclude_item_indices,
        )
        return [(self.movie_to_idx[b.movie_id], b.final_score) for b in breakdown if b.movie_id in self.movie_to_idx]
