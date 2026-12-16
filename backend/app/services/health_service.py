"""Service layer for backend, database, and configuration health checks."""

from __future__ import annotations

from typing import Any, Mapping

from app.config import get_safe_config_status
from app.extensions import mongo


def get_backend_health(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return core backend runtime status."""
    return {
        "service": config.get("APP_NAME", "CineMate API"),
        "version": config.get("APP_VERSION", "0.1.0"),
        "environment": config.get("ENV_NAME", "development"),
        "status": "healthy",
    }


def get_database_health() -> dict[str, Any]:
    """Verify MongoDB reachability using the centralised PyMongo manager."""
    return mongo.ping()


def get_config_health(config: dict[str, Any]) -> dict[str, Any]:
    """Return secret-free configuration readiness status."""
    return get_safe_config_status(config)
