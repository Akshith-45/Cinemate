"""TF-IDF Content-Based Recommender with user preference profiles and similar-item search (Phase 7)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class TfidfContentRecommender:
    """TF-IDF over genres, director, cast, franchise, and language."""

    def __init__(self) -> None:
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self.tfidf_matrix: csr_matrix | None = None
        self.item_sim_matrix: np.ndarray = np.empty((0, 0), dtype=np.float64)
        self.movie_ids: list[int] = []
        self.movie_to_idx: dict[int, int] = {}

    @staticmethod
    def _build_document(row: pd.Series) -> str:
        genres = " ".join(row.get("genres_list") or [])
        cast = " ".join(row.get("cast_list") or [])
        director = str(row.get("director") or "")
        franchise = str(row.get("franchise") or "")
        lang = str(row.get("language") or "")
        return f"{genres} {genres} {director} {cast} {franchise} lang_{lang}".strip()

    def fit(self, movies_df: pd.DataFrame) -> "TfidfContentRecommender":
        ordered = movies_df.sort_values("movie_id").reset_index(drop=True)
        self.movie_ids = ordered["movie_id"].astype(int).tolist()
        self.movie_to_idx = {mid: idx for idx, mid in enumerate(self.movie_ids)}
        docs = [self._build_document(row) for _, row in ordered.iterrows()]
        self.tfidf_matrix = self.vectorizer.fit_transform(docs)
        self.item_sim_matrix = cosine_similarity(self.tfidf_matrix)
        np.fill_diagonal(self.item_sim_matrix, 0.0)
        return self

    def similar_items(self, movie_id: int, *, top_k: int = 10) -> list[tuple[int, float]]:
        idx = self.movie_to_idx.get(int(movie_id))
        if idx is None:
            return []
        sims = self.item_sim_matrix[idx]
        top_indices = np.argsort(sims)[::-1][:top_k]
        return [(self.movie_ids[int(i)], float(sims[int(i)])) for i in top_indices]

    def build_user_profile(
        self,
        user_interactions: pd.DataFrame,
        *,
        min_rating: float = 6.0,
    ) -> np.ndarray:
        assert self.tfidf_matrix is not None
        dim = self.tfidf_matrix.shape[1]
        profile = np.zeros(dim, dtype=np.float64)
        total_w = 0.0
        for _, row in user_interactions.iterrows():
            mid = int(row["movie_id"])
            idx = self.movie_to_idx.get(mid)
            if idx is None:
                continue
            rating = float(row["rating"])
            rewatches = int(row.get("rewatch_count", 0))
            if rating >= min_rating or rewatches > 0:
                w = max(0.2, (rating - 5.0) / 5.0) + 0.25 * rewatches
                profile += w * self.tfidf_matrix[idx].toarray().ravel()
                total_w += w
        if total_w > 0:
            profile /= total_w
        norm = np.linalg.norm(profile)
        return profile / norm if norm > 0 else profile

    def predict_user_scores(self, user_interactions: pd.DataFrame) -> np.ndarray:
        assert self.tfidf_matrix is not None
        profile = self.build_user_profile(user_interactions)
        if np.linalg.norm(profile) == 0.0:
            return np.zeros(len(self.movie_ids), dtype=np.float64)
        scores = cosine_similarity(profile.reshape(1, -1), self.tfidf_matrix).ravel()
        return np.clip(scores, 0.0, 1.0)

    def recommend(
        self,
        user_interactions: pd.DataFrame,
        *,
        top_k: int = 10,
        exclude_item_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        scores = self.predict_user_scores(user_interactions)
        seen = exclude_item_indices or {
            self.movie_to_idx[int(mid)]
            for mid in user_interactions["movie_id"].tolist()
            if int(mid) in self.movie_to_idx
        }
        ranked = [
            (int(idx), float(scores[idx]))
            for idx in np.argsort(scores)[::-1]
            if int(idx) not in seen
        ]
        return ranked[:top_k]
