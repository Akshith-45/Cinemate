"""Stage 9: Content-based sparse cosine, Jaccard, and collaborative similarity."""

from __future__ import annotations

import math
from collections import defaultdict

from research.recommendation_engine.models import CleanInteractionRecord, FeatureVector


def cosine_similarity_sparse(vec_a: FeatureVector, vec_b: FeatureVector) -> float:
    """Compute exact cosine similarity between two L2-normalized sparse feature vectors."""
    if len(vec_a.weights) > len(vec_b.weights):
        vec_a, vec_b = vec_b, vec_a
    dot = 0.0
    for key, val in vec_a.weights.items():
        if key in vec_b.weights:
            dot += val * vec_b.weights[key]
    return max(0.0, min(1.0, round(dot, 6)))


def jaccard_similarity(items_a: tuple[str, ...], items_b: tuple[str, ...]) -> float:
    """Compute Jaccard index |A ∩ B| / |A ∪ B|."""
    set_a = set(items_a)
    set_b = set(items_b)
    if not set_a or not set_b:
        return 0.0
    return round(len(set_a & set_b) / len(set_a | set_b), 6)


def build_item_cooccurrence_similarity(
    interactions: list[CleanInteractionRecord],
    *,
    min_positive_rating: float = 6.5,
) -> dict[int, dict[int, float]]:
    """Compute item-item cosine co-occurrence matrix from positive user interactions."""
    user_items: dict[str, set[int]] = defaultdict(set)
    item_freq: dict[int, int] = defaultdict(int)

    for inter in interactions:
        if inter.rating >= min_positive_rating or inter.rewatch_count > 0:
            user_items[inter.user_id].add(inter.movie_id)

    co_counts: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for items in user_items.values():
        sorted_items = sorted(items)
        for i in sorted_items:
            item_freq[i] += 1
        for idx, i in enumerate(sorted_items):
            for j in sorted_items[idx + 1 :]:
                co_counts[i][j] += 1
                co_counts[j][i] += 1

    sim_matrix: dict[int, dict[int, float]] = defaultdict(dict)
    for i, neighbors in co_counts.items():
        for j, co in neighbors.items():
            denom = math.sqrt(item_freq[i] * item_freq[j])
            if denom > 0:
                sim_matrix[i][j] = round(co / denom, 6)
    return dict(sim_matrix)
