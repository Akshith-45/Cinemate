"""Centralised exception definitions and Flask error handlers."""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask
from werkzeug.exceptions import HTTPException

from app.utils.responses import error_response

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application exception mapped to a clean JSON HTTP response."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        code: str = "INTERNAL_ERROR",
        details: dict[str, Any] | None = None,
        errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details
        self.errors = errors


class ConfigurationError(AppError):
    """Raised when required configuration is missing or invalid."""

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=500,
            code="CONFIGURATION_ERROR",
            details=details,
        )


class DatabaseConnectionError(AppError):
    """Raised when MongoDB cannot be initialized or reached."""

    def __init__(
        self,
        message: str = "Database connection is unavailable.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=503,
            code="DATABASE_UNAVAILABLE",
            details=details,
        )


class ValidationError(AppError):
    """Raised when incoming request data fails validation."""

    def __init__(
        self,
        message: str = "Validation failed",
        errors: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=400,
            code="VALIDATION_ERROR",
            details=details,
            errors=errors,
        )


class AuthenticationError(AppError):
    """Raised when authentication fails or credentials/session are invalid."""

    def __init__(
        self,
        message: str = "Authentication required.",
        code: str = "UNAUTHORIZED",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=401,
            code=code,
            details=details,
        )


class AuthorizationError(AppError):
    """Raised when an authenticated user lacks permission or ownership."""

    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        code: str = "FORBIDDEN",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=403,
            code=code,
            details=details,
        )


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(
        self,
        message: str = "Requested resource was not found.",
        code: str = "NOT_FOUND",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=404,
            code=code,
            details=details,
        )


class ConflictError(AppError):
    """Raised on conflicting state such as duplicate accounts or usernames."""

    def __init__(
        self,
        message: str = "Resource conflict.",
        code: str = "CONFLICT",
        errors: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=409,
            code=code,
            details=details,
            errors=errors,
        )


class RateLimitError(AppError):
    """Raised when a client exceeds a configured rate limit."""

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        retry_after: int = 60,
    ) -> None:
        super().__init__(
            message=message,
            status_code=429,
            code="RATE_LIMIT_EXCEEDED",
            details={"retry_after_seconds": retry_after},
        )
        self.retry_after = retry_after


def register_error_handlers(app: Flask) -> None:
    """Register global JSON error handlers on the Flask application."""

    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError):
        logger.warning(
            "Handled application error",
            extra={"error_code": exc.code, "status_code": exc.status_code},
        )
        response, status_code = error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
            errors=exc.errors,
        )
        if isinstance(exc, RateLimitError):
            response.headers["Retry-After"] = str(exc.retry_after)
        return response, status_code

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        status_code = exc.code or 500
        code = (exc.name or "HTTP_ERROR").upper().replace(" ", "_")
        if status_code == 413:
            code = "PAYLOAD_TOO_LARGE"
        return error_response(
            code=code,
            message=exc.description or "HTTP error occurred.",
            status_code=status_code,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_exception(exc: Exception):
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            status_code=500,
        )
