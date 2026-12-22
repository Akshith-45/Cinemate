"""Independent similarity, hybrid ranking, and offline evaluation modules."""

from research.recommendation_engine.engine.evaluator import evaluate_recommendations
from research.recommendation_engine.engine.ranker import recommend_for_user
from research.recommendation_engine.engine.similarity import (
    build_item_cooccurrence_similarity,
    cosine_similarity_sparse,
    jaccard_similarity,
)

__all__ = [
    "cosine_similarity_sparse",
    "jaccard_similarity",
    "build_item_cooccurrence_similarity",
    "recommend_for_user",
    "evaluate_recommendations",
]
