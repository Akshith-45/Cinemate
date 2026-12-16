"""Authentication, CSRF, role-based access control, and ownership middleware."""

from __future__ import annotations

import logging
from functools import wraps
from typing import Callable

from flask import current_app, g, request

from app.services.session_service import (
    get_active_session,
    invalidate_session,
    verify_csrf_tokens,
)
from app.services.user_service import get_user_by_id
from app.utils.errors import AuthenticationError, AuthorizationError, NotFoundError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

STATE_CHANGING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _authenticate_request(*, enforce_csrf: bool = True) -> None:
    """Validate session cookie, active user account, and CSRF token on state-changing calls."""
    session_cookie_name = str(current_app.config.get("SESSION_COOKIE_NAME", "cm_session"))
    csrf_cookie_name = str(current_app.config.get("CSRF_COOKIE_NAME", "cm_csrf"))

    raw_session_token = request.cookies.get(session_cookie_name)
    session_doc = get_active_session(raw_session_token)
    if not session_doc:
        raise AuthenticationError(
            message="Authentication required. Please sign in.",
            code="UNAUTHORIZED",
        )

    try:
        user_doc = get_user_by_id(session_doc["user_id"])
    except NotFoundError as exc:
        invalidate_session(raw_session_token)
        raise AuthenticationError(
            message="Authenticated user account no longer exists.",
            code="UNAUTHORIZED",
        ) from exc

    if user_doc.get("account_status") != "active":
        invalidate_session(raw_session_token)
        raise AuthenticationError(
            message="User account is inactive.",
            code="ACCOUNT_INACTIVE",
        )

    if enforce_csrf and request.method in STATE_CHANGING_METHODS:
        cookie_csrf = request.cookies.get(csrf_cookie_name)
        header_csrf = request.headers.get("X-CSRF-Token")
        if not verify_csrf_tokens(session_doc, cookie_csrf, header_csrf):
            logger.warning(
                "Security event: CSRF validation failed",
                extra={
                    "user_id": str(user_doc["_id"]),
                    "method": request.method,
                    "path": request.path,
                },
            )
            raise AuthorizationError(
                message="CSRF validation failed. Missing or invalid X-CSRF-Token.",
                code="CSRF_VALIDATION_FAILED",
            )

    g.current_user = user_doc
    g.current_user_id = str(user_doc["_id"])
    g.current_session = session_doc
    g.raw_session_token = raw_session_token


def require_auth(fn: Callable) -> Callable:
    """Protect a route so only authenticated active users (with valid CSRF) may access it."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        _authenticate_request(enforce_csrf=True)
        return fn(*args, **kwargs)

    return wrapper


def optional_auth(fn: Callable) -> Callable:
    """Populate g.current_user when a valid session cookie exists; allow anonymous visitors."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        session_cookie_name = str(current_app.config.get("SESSION_COOKIE_NAME", "cm_session"))
        if not request.cookies.get(session_cookie_name):
            g.current_user = None
            g.current_user_id = None
            return fn(*args, **kwargs)

        try:
            _authenticate_request(enforce_csrf=False)
        except AuthenticationError:
            g.current_user = None
            g.current_user_id = None
        return fn(*args, **kwargs)

    return wrapper


def require_roles(*allowed_roles: str) -> Callable:
    """Protect a route by user role (RBAC)."""
    allowed = frozenset(allowed_roles)

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not hasattr(g, "current_user"):
                _authenticate_request(enforce_csrf=True)

            role = str(g.current_user.get("role", "user"))
            if role not in allowed:
                logger.warning(
                    "Security event: unauthorised role access attempt",
                    extra={
                        "user_id": g.current_user_id,
                        "role": role,
                        "required_roles": sorted(allowed),
                        "path": request.path,
                    },
                )
                raise AuthorizationError(
                    message="You do not have permission to access this resource.",
                    code="FORBIDDEN_ROLE",
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def ensure_ownership(resource_owner_id: str, *, allow_admin: bool = False) -> None:
    """Verify the authenticated user owns the target resource."""
    target_oid = validate_object_id(resource_owner_id, "user_id")
    current_id = getattr(g, "current_user_id", None)
    if not current_id:
        raise AuthenticationError()

    if str(target_oid) == current_id:
        return

    if allow_admin and g.current_user.get("role") == "admin":
        return

    logger.warning(
        "Security event: blocked cross-user ownership violation",
        extra={
            "actor_user_id": current_id,
            "target_user_id": str(target_oid),
            "path": request.path,
        },
    )
    raise AuthorizationError(
        message="You do not have permission to modify another user's resource.",
        code="FORBIDDEN_OWNERSHIP",
    )
