"""Stage 11: Reproducible offline leave-one-out / holdout evaluation & benchmarking."""

from __future__ import annotations

import math
from collections import defaultdict

from research.recommendation_engine.config import PipelineConfig
from research.recommendation_engine.engine.ranker import recommend_for_user
from research.recommendation_engine.engine.similarity import build_item_cooccurrence_similarity
from research.recommendation_engine.models import (
    BenchmarkMetrics,
    CleanInteractionRecord,
    CleanMovieRecord,
    FeatureVector,
)


def evaluate_recommendations(
    *,
    movies_by_id: dict[int, CleanMovieRecord],
    vectors_by_id: dict[int, FeatureVector],
    interactions: list[CleanInteractionRecord],
    config: PipelineConfig,
) -> BenchmarkMetrics:
    """Run chronological per-user holdout evaluation (last 2 relevant titles held out)."""
    by_user: dict[str, list[CleanInteractionRecord]] = defaultdict(list)
    for inter in interactions:
        by_user[inter.user_id].append(inter)

    train_interactions: list[CleanInteractionRecord] = []
    eval_splits: dict[str, tuple[list[CleanInteractionRecord], set[int]]] = {}

    for uid, items in sorted(by_user.items()):
        ordered = sorted(items, key=lambda x: x.timestamp_order)
        relevant = [
            x
            for x in ordered
            if x.rating >= config.min_rating_for_relevant
            and movies_by_id.get(x.movie_id) is not None
            and movies_by_id[x.movie_id].is_released
        ]
        if len(ordered) < 5 or len(relevant) < 2:
            train_interactions.extend(ordered)
            continue
        holdout_ids = {x.movie_id for x in relevant[-2:]}
        train_part = [x for x in ordered if x.movie_id not in holdout_ids]
        train_interactions.extend(train_part)
        eval_splits[uid] = (train_part, holdout_ids)

    collab_sim = build_item_cooccurrence_similarity(train_interactions)

    precisions: list[float] = []
    recalls: list[float] = []
    ndcgs: list[float] = []
    maps: list[float] = []
    hits: list[float] = []
    recommended_catalog: set[int] = set()

    k = config.top_k
    for uid, (train_part, holdout_ids) in sorted(eval_splits.items()):
        recs = recommend_for_user(
            uid,
            movies_by_id=movies_by_id,
            vectors_by_id=vectors_by_id,
            user_interactions=train_part,
            item_collab_sim=collab_sim,
            config=config,
            top_k=k,
        )
        rec_ids = [r.movie_id for r in recs]
        recommended_catalog.update(rec_ids)

        rel_hits = 0
        dcg = 0.0
        ap_sum = 0.0
        for rank_idx, mid in enumerate(rec_ids, start=1):
            if mid in holdout_ids:
                rel_hits += 1
                dcg += 1.0 / math.log2(rank_idx + 1)
                ap_sum += rel_hits / rank_idx

        ideal_hits = min(k, len(holdout_ids))
        idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))

        precisions.append(rel_hits / k)
        recalls.append(rel_hits / len(holdout_ids))
        ndcgs.append(dcg / idcg if idcg > 0 else 0.0)
        maps.append(ap_sum / len(holdout_ids))
        hits.append(1.0 if rel_hits > 0 else 0.0)

    n_eval = len(eval_splits)
    released_total = sum(1 for m in movies_by_id.values() if m.is_released)

    def _mean(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    return BenchmarkMetrics(
        evaluated_users=n_eval,
        top_k=k,
        precision_at_k=_mean(precisions),
        recall_at_k=_mean(recalls),
        ndcg_at_k=_mean(ndcgs),
        map_at_k=_mean(maps),
        hit_rate_at_k=_mean(hits),
        catalog_coverage=round(len(recommended_catalog) / max(1, released_total), 4),
    )
