"""Centralised configuration management for the CineMate backend."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = BACKEND_DIR / ".env"

CORE_REQUIRED_VARS: tuple[str, ...] = (
    "SECRET_KEY",
    "MONGO_URI",
    "DATABASE_NAME",
    "FRONTEND_URL",
)

FUTURE_INTEGRATION_VARS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "TMDB_ACCESS_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "CLOUDINARY_CLOUD_NAME",
    "CLOUDINARY_API_KEY",
    "CLOUDINARY_API_SECRET",
)

ALL_TRACKED_ENV_VARS: tuple[str, ...] = CORE_REQUIRED_VARS + FUTURE_INTEGRATION_VARS


def load_environment(env_file: Path | None = None) -> None:
    """Load environment variables from a .env file if present."""
    target = env_file or DEFAULT_ENV_PATH
    if target.exists():
        load_dotenv(dotenv_path=target, override=False)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class BaseConfig:
    """Base configuration shared across all environments."""

    APP_NAME: str = "RAID API"
    APP_VERSION: str = "0.2.0"
    ENV_NAME: str = "base"

    DEBUG: bool = False
    TESTING: bool = False

    SECRET_KEY: str = os.getenv("SECRET_KEY", "")
    MONGO_URI: str = os.getenv("MONGO_URI", "")
    DATABASE_NAME: str = os.getenv("DATABASE_NAME", "cinemate_db") or "cinemate_db"
    MONGO_SERVER_SELECTION_TIMEOUT_MS: int = int(
        os.getenv("MONGO_SERVER_SELECTION_TIMEOUT_MS", "5000")
    )
    MONGO_MAX_POOL_SIZE: int = int(os.getenv("MONGO_MAX_POOL_SIZE", "50"))
    MONGO_CONNECT_TIMEOUT_MS: int = int(os.getenv("MONGO_CONNECT_TIMEOUT_MS", "5000"))
    MONGO_SOCKET_TIMEOUT_MS: int = int(os.getenv("MONGO_SOCKET_TIMEOUT_MS", "10000"))

    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173") or "http://localhost:5173"
    CORS_ALLOWED_ORIGINS: str = os.getenv("CORS_ALLOWED_ORIGINS", "") or ""
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

    # Request & upload limits
    MAX_CONTENT_LENGTH: int = int(os.getenv("MAX_CONTENT_LENGTH", str(6 * 1024 * 1024)))
    MAX_PROFILE_IMAGE_BYTES: int = int(os.getenv("MAX_PROFILE_IMAGE_BYTES", str(5 * 1024 * 1024)))

    # Session & Cookie Security
    SESSION_COOKIE_NAME: str = "cm_session"
    CSRF_COOKIE_NAME: str = "cm_csrf"
    OAUTH_COOKIE_NAME: str = "cm_oauth_tx"
    SESSION_TTL_SECONDS: int = int(os.getenv("SESSION_TTL_SECONDS", "604800"))  # 7 days
    SESSION_REFRESH_THRESHOLD_SECONDS: int = int(
        os.getenv("SESSION_REFRESH_THRESHOLD_SECONDS", "86400")
    )
    OAUTH_STATE_TTL_SECONDS: int = int(os.getenv("OAUTH_STATE_TTL_SECONDS", "600"))
    COOKIE_SECURE: bool = _env_bool("COOKIE_SECURE", False)
    COOKIE_SAMESITE: str = os.getenv("COOKIE_SAMESITE", "Lax") or "Lax"

    # Rate Limiting
    AUTH_RATE_LIMIT_MAX: int = int(os.getenv("AUTH_RATE_LIMIT_MAX", "20"))
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60"))
    USERNAME_CHECK_RATE_LIMIT_MAX: int = int(os.getenv("USERNAME_CHECK_RATE_LIMIT_MAX", "30"))
    USERNAME_CHECK_RATE_LIMIT_WINDOW_SECONDS: int = int(
        os.getenv("USERNAME_CHECK_RATE_LIMIT_WINDOW_SECONDS", "60")
    )
    MOVIES_RATE_LIMIT_MAX: int = int(os.getenv("MOVIES_RATE_LIMIT_MAX", "60"))
    MOVIES_RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("MOVIES_RATE_LIMIT_WINDOW_SECONDS", "60"))
    ACTIVITY_RATE_LIMIT_MAX: int = int(os.getenv("ACTIVITY_RATE_LIMIT_MAX", "60"))
    ACTIVITY_RATE_LIMIT_WINDOW_SECONDS: int = int(
        os.getenv("ACTIVITY_RATE_LIMIT_WINDOW_SECONDS", "60")
    )
    REVIEWS_RATE_LIMIT_MAX: int = int(os.getenv("REVIEWS_RATE_LIMIT_MAX", "60"))
    REVIEWS_RATE_LIMIT_WINDOW_SECONDS: int = int(
        os.getenv("REVIEWS_RATE_LIMIT_WINDOW_SECONDS", "60")
    )

    # Integrations (Google OAuth & Cloudinary active in Stage 2; TMDB in Stage 3; AI future)
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    PRIMARY_AI_PROVIDER: str = (os.getenv("PRIMARY_AI_PROVIDER", "gemini") or "gemini").strip().lower()
    FALLBACK_AI_PROVIDER: str = (os.getenv("FALLBACK_AI_PROVIDER", "groq") or "groq").strip().lower()
    GIST_PROVIDER_TIMEOUT_SECONDS: int = int(os.getenv("GIST_PROVIDER_TIMEOUT_SECONDS", "20"))
    GIST_PROVIDER_MAX_RETRIES: int = int(os.getenv("GIST_PROVIDER_MAX_RETRIES", "2"))
    GIST_PROVIDER_RETRY_BACKOFF_SECONDS: float = float(
        os.getenv("GIST_PROVIDER_RETRY_BACKOFF_SECONDS", "0.8")
    )
    GIST_PROVIDER_MAX_RETRY_WAIT_SECONDS: float = float(
        os.getenv("GIST_PROVIDER_MAX_RETRY_WAIT_SECONDS", "6.0")
    )
    PREFERENCE_EXPLICIT_WEIGHT: float = float(os.getenv("PREFERENCE_EXPLICIT_WEIGHT", "0.6"))
    PREFERENCE_BEHAVIOURAL_WEIGHT: float = float(os.getenv("PREFERENCE_BEHAVIOURAL_WEIGHT", "0.4"))
    REC_WEIGHT_GENRES: float = float(os.getenv("REC_WEIGHT_GENRES", "2.5"))
    REC_WEIGHT_THEMES: float = float(os.getenv("REC_WEIGHT_THEMES", "2.0"))
    REC_WEIGHT_KEYWORDS: float = float(os.getenv("REC_WEIGHT_KEYWORDS", "1.2"))
    REC_WEIGHT_PATTERNS: float = float(os.getenv("REC_WEIGHT_PATTERNS", "1.5"))
    REC_WEIGHT_TONES: float = float(os.getenv("REC_WEIGHT_TONES", "1.4"))
    REC_WEIGHT_DIRECTORS: float = float(os.getenv("REC_WEIGHT_DIRECTORS", "2.2"))
    REC_WEIGHT_ACTORS: float = float(os.getenv("REC_WEIGHT_ACTORS", "1.4"))
    REC_WEIGHT_LANGUAGE: float = float(os.getenv("REC_WEIGHT_LANGUAGE", "1.0"))
    REC_WEIGHT_DECADE: float = float(os.getenv("REC_WEIGHT_DECADE", "0.9"))
    REC_WEIGHT_POPULARITY_PRIOR: float = float(os.getenv("REC_WEIGHT_POPULARITY_PRIOR", "0.25"))
    REC_CONFIDENCE_FLOOR: float = float(os.getenv("REC_CONFIDENCE_FLOOR", "0.35"))
    REC_CANDIDATE_POOL_LIMIT: int = int(os.getenv("REC_CANDIDATE_POOL_LIMIT", "200"))
    REC_RANK_RELEVANCE_WEIGHT: float = float(os.getenv("REC_RANK_RELEVANCE_WEIGHT", "0.75"))
    REC_RANK_NOVELTY_WEIGHT: float = float(os.getenv("REC_RANK_NOVELTY_WEIGHT", "0.15"))
    REC_RANK_QUALITY_WEIGHT: float = float(os.getenv("REC_RANK_QUALITY_WEIGHT", "0.10"))
    REC_DIVERSITY_STRENGTH: float = float(os.getenv("REC_DIVERSITY_STRENGTH", "0.35"))
    REC_NOVELTY_POPULARITY_PIVOT: float = float(os.getenv("REC_NOVELTY_POPULARITY_PIVOT", "120.0"))
    HYBRID_CONTENT_WEIGHT: float = float(os.getenv("HYBRID_CONTENT_WEIGHT", "0.65"))
    HYBRID_COLLAB_WEIGHT: float = float(os.getenv("HYBRID_COLLAB_WEIGHT", "0.35"))
    COLLAB_SIMILARITY_CACHE_TTL: int = int(os.getenv("COLLAB_SIMILARITY_CACHE_TTL", "900"))
    COLLAB_MAX_NEIGHBORS: int = int(os.getenv("COLLAB_MAX_NEIGHBORS", "25"))
    TMDB_ACCESS_TOKEN: str = os.getenv("TMDB_ACCESS_TOKEN", "")
    TMDB_BASE_URL: str = (
        os.getenv("TMDB_BASE_URL", "https://api.themoviedb.org/3") or "https://api.themoviedb.org/3"
    ).rstrip("/")
    TMDB_IMAGE_BASE_URL: str = (
        os.getenv("TMDB_IMAGE_BASE_URL", "https://image.tmdb.org/t/p") or "https://image.tmdb.org/t/p"
    ).rstrip("/")
    TMDB_REQUEST_TIMEOUT: float = float(os.getenv("TMDB_REQUEST_TIMEOUT", "10"))
    TMDB_CACHE_TTL: int = int(os.getenv("TMDB_CACHE_TTL", "3600"))
    TMDB_MAX_RETRIES: int = int(os.getenv("TMDB_MAX_RETRIES", "2"))
    TMDB_RETRY_BACKOFF_SECONDS: float = float(os.getenv("TMDB_RETRY_BACKOFF_SECONDS", "0.25"))
    TMDB_RETRY_MAX_WAIT_SECONDS: float = float(os.getenv("TMDB_RETRY_MAX_WAIT_SECONDS", "2.0"))
    TMDB_DEFAULT_LANGUAGE: str = os.getenv("TMDB_DEFAULT_LANGUAGE", "en-US") or "en-US"
    DEFAULT_COUNTRY_CODE: str = (
        os.getenv("DEFAULT_COUNTRY_CODE")
        or os.getenv("WATCH_PROVIDERS_DEFAULT_COUNTRY", "IN")
        or "IN"
    ).strip().upper() or "IN"
    TMDB_DEFAULT_REGION: str = (
        os.getenv("TMDB_DEFAULT_REGION") or DEFAULT_COUNTRY_CODE
    ).strip().upper() or "IN"
    WATCH_PROVIDERS_DEFAULT_COUNTRY: str = (
        os.getenv("WATCH_PROVIDERS_DEFAULT_COUNTRY") or DEFAULT_COUNTRY_CODE
    ).strip().upper() or "IN"
    WATCHMODE_API_KEY: str = os.getenv("WATCHMODE_API_KEY", "")
    INTEGRATION_ENCRYPTION_KEY: str = os.getenv("INTEGRATION_ENCRYPTION_KEY", "")
    WATCHMODE_BASE_URL: str = (
        os.getenv("WATCHMODE_BASE_URL", "https://api.watchmode.com/v1")
        or "https://api.watchmode.com/v1"
    ).rstrip("/")
    WATCHMODE_REQUEST_TIMEOUT: float = float(os.getenv("WATCHMODE_REQUEST_TIMEOUT", "8"))
    WATCHMODE_CACHE_TTL: int = int(os.getenv("WATCHMODE_CACHE_TTL", "21600"))
    WATCHMODE_SOURCES_CACHE_TTL: int = int(os.getenv("WATCHMODE_SOURCES_CACHE_TTL", "604800"))
    WATCHMODE_FETCH_SOURCE_LOGOS: bool = _env_bool("WATCHMODE_FETCH_SOURCE_LOGOS", True)
    WATCHMODE_ERROR_COOLDOWN_SECONDS: int = int(
        os.getenv("WATCHMODE_ERROR_COOLDOWN_SECONDS", "300")
    )
    WATCHMODE_QUOTA_RESET_SECONDS: int = int(os.getenv("WATCHMODE_QUOTA_RESET_SECONDS", "0"))
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    CLOUDINARY_CLOUD_NAME: str = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY: str = os.getenv("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET: str = os.getenv("CLOUDINARY_API_SECRET", "")

    @classmethod
    def refresh_from_env(cls) -> dict[str, Any]:
        """Read fresh values from os.environ for dynamic instantiation."""
        return {
            "SECRET_KEY": os.getenv("SECRET_KEY", ""),
            "MONGO_URI": os.getenv("MONGO_URI", ""),
            "DATABASE_NAME": os.getenv("DATABASE_NAME", "cinemate_db") or "cinemate_db",
            "MONGO_SERVER_SELECTION_TIMEOUT_MS": int(
                os.getenv("MONGO_SERVER_SELECTION_TIMEOUT_MS", "5000")
            ),
            "FRONTEND_URL": os.getenv("FRONTEND_URL", "http://localhost:5173") or "http://localhost:5173",
            "CORS_ALLOWED_ORIGINS": os.getenv("CORS_ALLOWED_ORIGINS", "") or "",
            "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO").upper(),
            "MAX_CONTENT_LENGTH": int(os.getenv("MAX_CONTENT_LENGTH", str(6 * 1024 * 1024))),
            "MAX_PROFILE_IMAGE_BYTES": int(os.getenv("MAX_PROFILE_IMAGE_BYTES", str(5 * 1024 * 1024))),
            "SESSION_TTL_SECONDS": int(os.getenv("SESSION_TTL_SECONDS", "604800")),
            "SESSION_REFRESH_THRESHOLD_SECONDS": int(
                os.getenv("SESSION_REFRESH_THRESHOLD_SECONDS", "86400")
            ),
            "OAUTH_STATE_TTL_SECONDS": int(os.getenv("OAUTH_STATE_TTL_SECONDS", "600")),
            "COOKIE_SAMESITE": os.getenv("COOKIE_SAMESITE", "Lax") or "Lax",
            "AUTH_RATE_LIMIT_MAX": int(os.getenv("AUTH_RATE_LIMIT_MAX", "20")),
            "AUTH_RATE_LIMIT_WINDOW_SECONDS": int(os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")),
            "MOVIES_RATE_LIMIT_MAX": int(os.getenv("MOVIES_RATE_LIMIT_MAX", "60")),
            "MOVIES_RATE_LIMIT_WINDOW_SECONDS": int(
                os.getenv("MOVIES_RATE_LIMIT_WINDOW_SECONDS", "60")
            ),
            "ACTIVITY_RATE_LIMIT_MAX": int(os.getenv("ACTIVITY_RATE_LIMIT_MAX", "60")),
            "ACTIVITY_RATE_LIMIT_WINDOW_SECONDS": int(
                os.getenv("ACTIVITY_RATE_LIMIT_WINDOW_SECONDS", "60")
            ),
            "REVIEWS_RATE_LIMIT_MAX": int(os.getenv("REVIEWS_RATE_LIMIT_MAX", "60")),
            "REVIEWS_RATE_LIMIT_WINDOW_SECONDS": int(
                os.getenv("REVIEWS_RATE_LIMIT_WINDOW_SECONDS", "60")
            ),
            "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),
            "GROQ_API_KEY": os.getenv("GROQ_API_KEY", ""),
            "PRIMARY_AI_PROVIDER": (
                os.getenv("PRIMARY_AI_PROVIDER", "gemini") or "gemini"
            ).strip().lower(),
            "FALLBACK_AI_PROVIDER": (
                os.getenv("FALLBACK_AI_PROVIDER", "groq") or "groq"
            ).strip().lower(),
            "GIST_PROVIDER_TIMEOUT_SECONDS": int(os.getenv("GIST_PROVIDER_TIMEOUT_SECONDS", "20")),
            "GIST_PROVIDER_MAX_RETRIES": int(os.getenv("GIST_PROVIDER_MAX_RETRIES", "2")),
            "GIST_PROVIDER_RETRY_BACKOFF_SECONDS": float(
                os.getenv("GIST_PROVIDER_RETRY_BACKOFF_SECONDS", "0.8")
            ),
            "GIST_PROVIDER_MAX_RETRY_WAIT_SECONDS": float(
                os.getenv("GIST_PROVIDER_MAX_RETRY_WAIT_SECONDS", "6.0")
            ),
            "PREFERENCE_EXPLICIT_WEIGHT": float(os.getenv("PREFERENCE_EXPLICIT_WEIGHT", "0.6")),
            "PREFERENCE_BEHAVIOURAL_WEIGHT": float(
                os.getenv("PREFERENCE_BEHAVIOURAL_WEIGHT", "0.4")
            ),
            "PREFERENCE_EXPLICIT_WEIGHT": float(os.getenv("PREFERENCE_EXPLICIT_WEIGHT", "0.6")),
            "PREFERENCE_BEHAVIOURAL_WEIGHT": float(os.getenv("PREFERENCE_BEHAVIOURAL_WEIGHT", "0.4")),
            "REC_WEIGHT_GENRES": float(os.getenv("REC_WEIGHT_GENRES", "2.5")),
            "REC_WEIGHT_THEMES": float(os.getenv("REC_WEIGHT_THEMES", "2.0")),
            "REC_WEIGHT_KEYWORDS": float(os.getenv("REC_WEIGHT_KEYWORDS", "1.2")),
            "REC_WEIGHT_PATTERNS": float(os.getenv("REC_WEIGHT_PATTERNS", "1.5")),
            "REC_WEIGHT_TONES": float(os.getenv("REC_WEIGHT_TONES", "1.4")),
            "REC_WEIGHT_DIRECTORS": float(os.getenv("REC_WEIGHT_DIRECTORS", "2.2")),
            "REC_WEIGHT_ACTORS": float(os.getenv("REC_WEIGHT_ACTORS", "1.4")),
            "REC_WEIGHT_LANGUAGE": float(os.getenv("REC_WEIGHT_LANGUAGE", "1.0")),
            "REC_WEIGHT_DECADE": float(os.getenv("REC_WEIGHT_DECADE", "0.9")),
            "REC_WEIGHT_POPULARITY_PRIOR": float(os.getenv("REC_WEIGHT_POPULARITY_PRIOR", "0.25")),
            "REC_CONFIDENCE_FLOOR": float(os.getenv("REC_CONFIDENCE_FLOOR", "0.35")),
            "REC_CANDIDATE_POOL_LIMIT": int(os.getenv("REC_CANDIDATE_POOL_LIMIT", "200")),
            "REC_RANK_RELEVANCE_WEIGHT": float(os.getenv("REC_RANK_RELEVANCE_WEIGHT", "0.75")),
            "REC_RANK_NOVELTY_WEIGHT": float(os.getenv("REC_RANK_NOVELTY_WEIGHT", "0.15")),
            "REC_RANK_QUALITY_WEIGHT": float(os.getenv("REC_RANK_QUALITY_WEIGHT", "0.10")),
            "REC_DIVERSITY_STRENGTH": float(os.getenv("REC_DIVERSITY_STRENGTH", "0.35")),
            "REC_NOVELTY_POPULARITY_PIVOT": float(os.getenv("REC_NOVELTY_POPULARITY_PIVOT", "120.0")),
            "HYBRID_CONTENT_WEIGHT": float(os.getenv("HYBRID_CONTENT_WEIGHT", "0.65")),
            "HYBRID_COLLAB_WEIGHT": float(os.getenv("HYBRID_COLLAB_WEIGHT", "0.35")),
            "COLLAB_SIMILARITY_CACHE_TTL": int(os.getenv("COLLAB_SIMILARITY_CACHE_TTL", "900")),
            "COLLAB_MAX_NEIGHBORS": int(os.getenv("COLLAB_MAX_NEIGHBORS", "25")),
            "TMDB_ACCESS_TOKEN": os.getenv("TMDB_ACCESS_TOKEN", ""),
            "TMDB_BASE_URL": (
                os.getenv("TMDB_BASE_URL", "https://api.themoviedb.org/3")
                or "https://api.themoviedb.org/3"
            ).rstrip("/"),
            "TMDB_IMAGE_BASE_URL": (
                os.getenv("TMDB_IMAGE_BASE_URL", "https://image.tmdb.org/t/p")
                or "https://image.tmdb.org/t/p"
            ).rstrip("/"),
            "TMDB_REQUEST_TIMEOUT": float(os.getenv("TMDB_REQUEST_TIMEOUT", "10")),
            "TMDB_CACHE_TTL": int(os.getenv("TMDB_CACHE_TTL", "3600")),
            "TMDB_MAX_RETRIES": int(os.getenv("TMDB_MAX_RETRIES", "2")),
            "TMDB_RETRY_BACKOFF_SECONDS": float(os.getenv("TMDB_RETRY_BACKOFF_SECONDS", "0.25")),
            "TMDB_RETRY_MAX_WAIT_SECONDS": float(os.getenv("TMDB_RETRY_MAX_WAIT_SECONDS", "2.0")),
            "TMDB_DEFAULT_LANGUAGE": os.getenv("TMDB_DEFAULT_LANGUAGE", "en-US") or "en-US",
            "DEFAULT_COUNTRY_CODE": (
                os.getenv("DEFAULT_COUNTRY_CODE")
                or os.getenv("WATCH_PROVIDERS_DEFAULT_COUNTRY", "IN")
                or "IN"
            ).strip().upper() or "IN",
            "TMDB_DEFAULT_REGION": (
                os.getenv("TMDB_DEFAULT_REGION")
                or os.getenv("WATCH_PROVIDERS_DEFAULT_COUNTRY", "IN")
                or "IN"
            ).strip().upper() or "IN",
            "WATCH_PROVIDERS_DEFAULT_COUNTRY": (
                os.getenv("WATCH_PROVIDERS_DEFAULT_COUNTRY")
                or os.getenv("DEFAULT_COUNTRY_CODE", "IN")
                or "IN"
            ).strip().upper() or "IN",
            "WATCHMODE_API_KEY": os.getenv("WATCHMODE_API_KEY", ""),
            "WATCHMODE_BASE_URL": (
                os.getenv("WATCHMODE_BASE_URL", "https://api.watchmode.com/v1")
                or "https://api.watchmode.com/v1"
            ).rstrip("/"),
            "WATCHMODE_REQUEST_TIMEOUT": float(os.getenv("WATCHMODE_REQUEST_TIMEOUT", "8")),
            "WATCHMODE_CACHE_TTL": int(os.getenv("WATCHMODE_CACHE_TTL", "21600")),
            "WATCHMODE_SOURCES_CACHE_TTL": int(os.getenv("WATCHMODE_SOURCES_CACHE_TTL", "604800")),
            "WATCHMODE_FETCH_SOURCE_LOGOS": _env_bool("WATCHMODE_FETCH_SOURCE_LOGOS", True),
            "WATCHMODE_ERROR_COOLDOWN_SECONDS": int(
                os.getenv("WATCHMODE_ERROR_COOLDOWN_SECONDS", "300")
            ),
            "WATCHMODE_QUOTA_RESET_SECONDS": int(
                os.getenv("WATCHMODE_QUOTA_RESET_SECONDS", "0")
            ),
            "GOOGLE_CLIENT_ID": os.getenv("GOOGLE_CLIENT_ID", ""),
            "GOOGLE_CLIENT_SECRET": os.getenv("GOOGLE_CLIENT_SECRET", ""),
            "CLOUDINARY_CLOUD_NAME": os.getenv("CLOUDINARY_CLOUD_NAME", ""),
            "CLOUDINARY_API_KEY": os.getenv("CLOUDINARY_API_KEY", ""),
            "CLOUDINARY_API_SECRET": os.getenv("CLOUDINARY_API_SECRET", ""),
            "WATCHMODE_API_KEY": os.getenv("WATCHMODE_API_KEY", ""),
            "INTEGRATION_ENCRYPTION_KEY": os.getenv("INTEGRATION_ENCRYPTION_KEY", ""),
        }


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    ENV_NAME = "development"
    DEBUG = True
    LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG").upper()
    COOKIE_SECURE = _env_bool("COOKIE_SECURE", False)


class TestingConfig(BaseConfig):
    """Automated test suite configuration."""

    ENV_NAME = "testing"
    TESTING = True
    DEBUG = False
    SECRET_KEY = "test-secret-key"
    DATABASE_NAME = "cinemate_db"
    MONGO_SERVER_SELECTION_TIMEOUT_MS = 500
    TMDB_RETRY_BACKOFF_SECONDS = 0.01
    COOKIE_SECURE = False


class ProductionConfig(BaseConfig):
    """Production configuration."""

    ENV_NAME = "production"
    DEBUG = False
    TESTING = False
    COOKIE_SECURE = _env_bool("COOKIE_SECURE", True)
    SESSION_COOKIE_HTTPONLY = True
    PREFERRED_URL_SCHEME = "https"


class StagingConfig(ProductionConfig):
    """Staging configuration mirroring production HTTPS/cookie hardening."""

    ENV_NAME = "staging"


CONFIG_MAP: dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "staging": StagingConfig,
    "production": ProductionConfig,
    "prod": ProductionConfig,
}


def get_config_class(env_name: str | None = None) -> type[BaseConfig]:
    """Resolve the configuration class safely; unrecognized names never fall back to DEBUG mode."""
    resolved = (env_name or os.getenv("FLASK_ENV", "development")).strip().lower()
    if resolved in CONFIG_MAP:
        return CONFIG_MAP[resolved]
    raise ValueError(f"Unsupported FLASK_ENV configuration: {resolved!r}")


def get_missing_core_vars(config: dict[str, Any]) -> list[str]:
    """Return the list of core required environment variables that are unset or blank."""
    missing: list[str] = []
    for var_name in CORE_REQUIRED_VARS:
        value = config.get(var_name)
        if not isinstance(value, str) or not value.strip():
            missing.append(var_name)
    return missing


def get_safe_config_status(config: dict[str, Any]) -> dict[str, Any]:
    """Build a secret-free summary of configuration completeness."""
    core_status: dict[str, dict[str, bool]] = {}
    for var_name in CORE_REQUIRED_VARS:
        value = config.get(var_name)
        core_status[var_name] = {
            "configured": bool(isinstance(value, str) and value.strip()),
            "required": True,
        }

    future_status: dict[str, dict[str, bool]] = {}
    for var_name in FUTURE_INTEGRATION_VARS:
        value = config.get(var_name)
        future_status[var_name] = {
            "configured": bool(isinstance(value, str) and value.strip()),
            "required": False,
        }

    missing_core = [name for name, meta in core_status.items() if not meta["configured"]]
    missing_future = [name for name, meta in future_status.items() if not meta["configured"]]

    return {
        "status": "ready" if not missing_core else "incomplete",
        "environment": config.get("ENV_NAME", "development"),
        "database_name": config.get("DATABASE_NAME", "cinemate_db"),
        "frontend_url": config.get("FRONTEND_URL", "http://localhost:5173"),
        "missing_required": missing_core,
        "missing_optional": missing_future,
        "core": core_status,
        "integrations": future_status,
    }
