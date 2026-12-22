"""Custom exception hierarchy for the independent recommendation research subsystem."""

from __future__ import annotations


class ResearchEngineError(Exception):
    """Base exception for all research recommendation subsystem failures."""


class ConfigurationError(ResearchEngineError):
    """Raised when pipeline configuration parameters are invalid."""


class SchemaValidationError(ResearchEngineError):
    """Raised when ingested records fail structural schema validation."""


class PipelineStageError(ResearchEngineError):
    """Raised when a data-engineering or scoring stage encounters an unrecoverable error."""
