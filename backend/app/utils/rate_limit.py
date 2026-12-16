"""In-memory sliding-window rate limiter for authentication and sensitive endpoints."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Callable

from flask import current_app, g, request

from app.utils.errors import RateLimitError

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        """Record an attempt and return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= max_requests:
                retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets."""
        with self._lock:
            self._buckets.clear()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    """Return the application's rate limiter instance."""
    limiter = current_app.extensions.get("rate_limiter")
    if limiter is None:
        limiter = SlidingWindowRateLimiter()
        current_app.extensions["rate_limiter"] = limiter
    return limiter


def rate_limit(
    scope: str,
    *,
    max_requests_config: str = "AUTH_RATE_LIMIT_MAX",
    window_config: str = "AUTH_RATE_LIMIT_WINDOW_SECONDS",
    default_max: int = 20,
    default_window: int = 60,
) -> Callable:
    """Decorator enforcing per-client sliding-window rate limits."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            max_requests = int(current_app.config.get(max_requests_config, default_max))
            window_seconds = int(current_app.config.get(window_config, default_window))

            actor = getattr(g, "current_user_id", None) or request.remote_addr or "unknown"
            key = f"{scope}:{actor}"

            allowed, retry_after = get_rate_limiter().check(key, max_requests, window_seconds)
            if not allowed:
                logger.warning(
                    "Rate limit exceeded",
                    extra={"scope": scope, "path": request.path, "retry_after": retry_after},
                )
                raise RateLimitError(
                    message="Too many requests. Please wait before trying again.",
                    retry_after=retry_after,
                )

            return fn(*args, **kwargs)

        return wrapper

    return decorator
