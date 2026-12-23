"""Advanced collaborative filtering models package (Phase 6)."""

from research.recommendation_engine.advanced_models.bpr import BPRRecommender
from research.recommendation_engine.advanced_models.factorization_machines import FactorizationMachineRecommender
from research.recommendation_engine.advanced_models.implicit_als import ImplicitALSRecommender
from research.recommendation_engine.advanced_models.matrix_factorization import BiasedMatrixFactorization
from research.recommendation_engine.advanced_models.neural_cf import (
    GMFRecommender,
    MLPRecommender,
    NeuMFRecommender,
    NeuralCFRecommender,
)
from research.recommendation_engine.advanced_models.svd import TruncatedSVDRecommender

__all__ = [
    "BPRRecommender",
    "BiasedMatrixFactorization",
    "FactorizationMachineRecommender",
    "GMFRecommender",
    "ImplicitALSRecommender",
    "MLPRecommender",
    "NeuMFRecommender",
    "NeuralCFRecommender",
    "TruncatedSVDRecommender",
]
