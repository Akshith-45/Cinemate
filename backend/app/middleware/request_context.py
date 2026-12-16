"""Request correlation, security headers, and structured access logging middleware."""

from __future__ import annotations

import logging
import time
from uuid import uuid4

from flask import Flask, Response, g, request

logger = logging.getLogger(__name__)


def register_middleware(app: Flask) -> None:
    """Register request lifecycle hooks for tracing, security headers, and logging."""

    @app.before_request
    def attach_request_context() -> None:
        g.request_id = request.headers.get("X-Request-ID") or uuid4().hex
        g.request_start_time = time.perf_counter()

    @app.after_request
    def log_and_tag_response(response: Response) -> Response:
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-XSS-Protection", "0")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if app.config.get("COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        if request.path.startswith("/api/auth"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"

        start_time = getattr(g, "request_start_time", None)
        duration_ms = (
            round((time.perf_counter() - start_time) * 1000, 2)
            if start_time is not None
            else None
        )

        logger.info(
            "HTTP request completed",
            extra={
                "method": request.method,
                "path": request.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "remote_addr": request.remote_addr,
            },
        )
        return response
