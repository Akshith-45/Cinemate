"""Health and readiness API endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app

from app.services.health_service import (
    get_backend_health,
    get_config_health,
    get_database_health,
)
from app.utils.responses import success_response

health_bp = Blueprint("health", __name__, url_prefix="/api/health")


@health_bp.get("")
def check_backend_health():
    """GET /api/health - Return backend service health status."""
    payload = get_backend_health(current_app.config)
    return success_response(
        data=payload,
        message="CineMate backend is running.",
        status_code=200,
    )


@health_bp.get("/database")
def check_database_health():
    """GET /api/health/database - Verify MongoDB Atlas connectivity."""
    payload = get_database_health()
    return success_response(
        data=payload,
        message="MongoDB connection is healthy.",
        status_code=200,
    )


@health_bp.get("/config")
def check_config_health():
    """GET /api/health/config - Return safe, secret-free configuration status."""
    payload = get_config_health(current_app.config)
    return success_response(
        data=payload,
        message="Configuration status retrieved.",
        status_code=200,
    )


@health_bp.get("/ready")
def check_readiness():
    """GET /api/health/ready - Readiness probe verifying config and MongoDB connectivity."""
    cfg = get_config_health(current_app.config)
    db = get_database_health()
    return success_response(
        data={"status": "ready", "config": cfg.get("status"), "database": db.get("connected")},
        message="CineMate backend is ready.",
        status_code=200,
    )


@health_bp.get("/opening-sound")
def get_opening_sound():
    """GET /api/health/opening-sound - Public read-only active opening sound configuration."""
    from app.services.opening_sound_service import get_public_opening_sound_config

    return success_response(
        data={"opening_sound": get_public_opening_sound_config()},
        message="Opening sound configuration retrieved.",
        status_code=200,
    )
