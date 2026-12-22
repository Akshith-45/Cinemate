"""Typed configuration management and validation for the research pipeline."""

from __future__ import annotations

from dataclasses import dataclass

from research.recommendation_engine.exceptions import ConfigurationError


@dataclass(frozen=True)
class PipelineConfig:
    """Validated configuration for reproducible recommendation experiments."""

    seed: int = 42
    num_synthetic_movies: int = 120
    num_synthetic_users: int = 40
    top_k: int = 10
    reference_year: int = 2026
    content_weight: float = 0.55
    collaborative_weight: float = 0.25
    quality_weight: float = 0.15
    franchise_boost: float = 0.05
    diversity_lambda: float = 0.85
    min_rating_for_relevant: float = 7.0

    def __post_init__(self) -> None:
        if self.num_synthetic_movies < 10:
            raise ConfigurationError("num_synthetic_movies must be >= 10")
        if self.num_synthetic_users < 5:
            raise ConfigurationError("num_synthetic_users must be >= 5")
        if self.top_k < 1:
            raise ConfigurationError("top_k must be >= 1")
        if not (0.0 <= self.diversity_lambda <= 1.0):
            raise ConfigurationError("diversity_lambda must be between 0.0 and 1.0")
        total_w = self.content_weight + self.collaborative_weight + self.quality_weight
        if abs(total_w - 0.95) > 0.25 or any(
            w < 0.0 for w in (self.content_weight, self.collaborative_weight, self.quality_weight, self.franchise_boost)
        ):
            raise ConfigurationError("Scoring weights must be non-negative and balanced.")
