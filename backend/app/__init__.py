"""Flask application factory for the CineMate backend."""

from __future__ import annotations

import logging
from typing import Any

import truststore

# Inject the OS trust store into Python's ssl module before requests, urllib3,
# or google-auth initialize any SSL contexts.
truststore.inject_into_ssl()

from flask import Flask

from app.config import (
    BaseConfig,
    get_config_class,
    get_missing_core_vars,
    load_environment,
)
from app.extensions import cors, mongo
from app.middleware import register_middleware
from app.routes import register_blueprints
from app.utils.errors import ConfigurationError, register_error_handlers
from app.utils.logging import configure_logging
from app.utils.rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)


def _validate_configuration(app: Flask) -> None:
    """Check required environment variables and fail fast in staging/production."""
    missing = get_missing_core_vars(app.config)
    env_name = str(app.config.get("ENV_NAME", "development")).lower()
    if env_name in {"production", "staging"}:
        if missing:
            raise ConfigurationError(
                message="Missing required production environment variables.",
                details={"missing_variables": missing},
            )
        if app.config.get("DEBUG") or app.debug:
            raise ConfigurationError(
                message="DEBUG mode cannot be enabled in production or staging.",
                details={"environment": env_name},
            )
        secret = str(app.config.get("SECRET_KEY") or "").strip()
        if len(secret) < 16 or secret.lower().startswith(("dev", "test", "replace", "change", "your-")):
            raise ConfigurationError(
                message="SECRET_KEY is missing or insecure for production or staging.",
                details={"environment": env_name},
            )
        return

    if not missing:
        return

    if not app.config.get("TESTING", False):
        logger.warning(
            "Missing core environment variables; some capabilities may be degraded",
            extra={"missing_variables": missing, "environment": env_name},
        )


def create_app(
    config_name: str | None = None,
    config_overrides: dict[str, Any] | None = None,
    load_env: bool = True,
) -> Flask:
    """Create and configure a Flask application instance."""
    if load_env:
        load_environment()

    app = Flask(__name__)

    config_cls = get_config_class(config_name)
    app.config.from_object(config_cls)
    if config_cls.ENV_NAME != "testing":
        app.config.update(BaseConfig.refresh_from_env())

    if config_overrides:
        app.config.update(config_overrides)

    app.extensions["rate_limiter"] = SlidingWindowRateLimiter()

    configure_logging(app)
    _validate_configuration(app)

    frontend_origin = str(app.config.get("FRONTEND_URL", "http://localhost:5173")).rstrip("/")
    raw_extra = str(app.config.get("CORS_ALLOWED_ORIGINS") or "")
    candidate_origins = [
        frontend_origin,
        *[item.strip().rstrip("/") for item in raw_extra.split(",") if item.strip()],
        "https://raid-movies.vercel.app",
        "https://cinemate-opal-xi.vercel.app",
    ]
    if str(app.config.get("ENV_NAME", "development")).lower() == "development":
        if "localhost" in frontend_origin:
            candidate_origins.append(frontend_origin.replace("localhost", "127.0.0.1"))
        elif "127.0.0.1" in frontend_origin:
            candidate_origins.append(frontend_origin.replace("127.0.0.1", "localhost"))

    allowed_origins: list[str] = []
    for origin in candidate_origins:
        # Never allow wildcard origins with credentialed requests
        if not origin or origin == "*" or origin in allowed_origins:
            continue
        allowed_origins.append(origin)

    cors.init_app(
        app,
        resources={
            r"/api/*": {
                "origins": allowed_origins,
                "methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                "allow_headers": [
                    "Content-Type",
                    "Authorization",
                    "X-Request-ID",
                    "X-CSRF-Token",
                ],
                "supports_credentials": True,
                "max_age": 600,
            }
        },
    )

    mongo.init_app(app)
    register_middleware(app)
    register_error_handlers(app)
    register_blueprints(app)

    @app.cli.command("bootstrap-admin")
    def bootstrap_admin_cli() -> None:
        """Create or promote an initial administrator account from environment variables or prompt."""
        import getpass
        import os

        from app.services.auth_service import bootstrap_admin_user

        username = os.getenv("CINEMATE_ADMIN_USERNAME") or input("Admin username: ").strip()
        email = os.getenv("CINEMATE_ADMIN_EMAIL") or input("Admin email: ").strip()
        password = os.getenv("CINEMATE_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
        display_name = os.getenv("CINEMATE_ADMIN_DISPLAY_NAME") or "CineMate Admin"
        admin_user = bootstrap_admin_user(
            username=username,
            email=email,
            password=password,
            display_name=display_name,
        )
        print(f"Administrator ready: @{admin_user.get('username')} ({admin_user.get('email')})")

    logger.info(
        "CineMate Flask application initialized",
        extra={
            "environment": app.config.get("ENV_NAME"),
            "database": app.config.get("DATABASE_NAME"),
            "frontend_origin": frontend_origin,
        },
    )

    return app
