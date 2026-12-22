"""Stage 10: Hybrid recommendation scoring, release filtering, and MMR diversity ranking."""

from __future__ import annotations

from research.recommendation_engine.config import PipelineConfig
from research.recommendation_engine.engine.similarity import cosine_similarity_sparse
from research.recommendation_engine.models import (
    CleanInteractionRecord,
    CleanMovieRecord,
    FeatureVector,
    ScoredRecommendation,
)


def recommend_for_user(
    user_id: str,
    *,
    movies_by_id: dict[int, CleanMovieRecord],
    vectors_by_id: dict[int, FeatureVector],
    user_interactions: list[CleanInteractionRecord],
    item_collab_sim: dict[int, dict[int, float]],
    config: PipelineConfig,
    top_k: int | None = None,
) -> list[ScoredRecommendation]:
    """Generate explainable, release-eligible, diversity-aware recommendations for a user."""
    k = top_k or config.top_k
    seen_ids = {i.movie_id for i in user_interactions}

    # Weight positive user history by rating + rewatch intensity
    seed_weights: list[tuple[int, float]] = []
    preferred_franchises: set[str] = set()
    for inter in user_interactions:
        if inter.rating >= 6.0 or inter.rewatch_count > 0:
            w = max(0.2, (inter.rating - 5.0) / 5.0) + (0.25 * inter.rewatch_count)
            seed_weights.append((inter.movie_id, w))
            m = movies_by_id.get(inter.movie_id)
            if m and m.franchise:
                preferred_franchises.add(m.franchise)

    total_seed_w = sum(w for _, w in seed_weights) or 1.0
    candidates: list[ScoredRecommendation] = []

    for mid, movie in movies_by_id.items():
        if mid in seen_ids or not movie.is_released:
            continue
        cand_vec = vectors_by_id.get(mid)
        if cand_vec is None:
            continue

        # Content similarity (weighted average against positive user history)
        content_sim = 0.0
        collab_sim = 0.0
        best_seed_id: int | None = None
        best_seed_sim = -1.0

        for sid, sw in seed_weights:
            s_vec = vectors_by_id.get(sid)
            if s_vec is not None:
                cs = cosine_similarity_sparse(cand_vec, s_vec)
                content_sim += (sw / total_seed_w) * cs
                if cs > best_seed_sim:
                    best_seed_sim = cs
                    best_seed_id = sid
            collab_sim += (sw / total_seed_w) * item_collab_sim.get(sid, {}).get(mid, 0.0)

        quality_prior = 0.65 * movie.vote_scaled + 0.35 * movie.popularity_scaled
        franchise_bonus = config.franchise_boost if (movie.franchise and movie.franchise in preferred_franchises) else 0.0

        final_score = (
            config.content_weight * content_sim
            + config.collaborative_weight * collab_sim
            + config.quality_weight * quality_prior
            + franchise_bonus
        )

        reasons: list[str] = []
        if franchise_bonus > 0 and movie.franchise:
            reasons.append(f"Same franchise ({movie.franchise})")
        if best_seed_id is not None and best_seed_sim >= 0.25:
            reasons.append(f"Similar to {movies_by_id[best_seed_id].title}")
        if collab_sim >= 0.15:
            reasons.append("Strong co-watch signal")
        if not reasons:
            reasons.append("High quality & genre alignment")

        candidates.append(
            ScoredRecommendation(
                movie_id=mid,
                title=movie.title,
                release_year=movie.release_year,
                genres=movie.genres,
                final_score=round(final_score, 6),
                content_similarity=round(content_sim, 6),
                collaborative_similarity=round(collab_sim, 6),
                quality_prior=round(quality_prior, 6),
                franchise_bonus=round(franchise_bonus, 6),
                reasons=tuple(reasons),
            )
        )

    candidates.sort(key=lambda r: (-r.final_score, r.movie_id))

    # Maximal Marginal Relevance (MMR) re-ranking for controlled diversity
    if config.diversity_lambda >= 0.999 or len(candidates) <= 1:
        return candidates[:k]

    pool = candidates[: max(k * 3, k)]
    selected: list[ScoredRecommendation] = []
    remaining = list(pool)

    while remaining and len(selected) < k:
        best_idx = 0
        best_mmr = -1e9
        for idx, cand in enumerate(remaining):
            if not selected:
                mmr_score = cand.final_score
            else:
                max_sim_to_selected = max(
                    cosine_similarity_sparse(vectors_by_id[cand.movie_id], vectors_by_id[s.movie_id])
                    for s in selected
                )
                mmr_score = (
                    config.diversity_lambda * cand.final_score
                    - (1.0 - config.diversity_lambda) * max_sim_to_selected
                )
            if mmr_score > best_mmr:
                best_mmr = mmr_score
                best_idx = idx
        selected.append(remaining.pop(best_idx))

    return selected
