"""Authentication orchestration service combining Google OAuth and sessions."""

from __future__ import annotations

import logging
from typing import Any

from app.models import serialize_user
from app.services.google_oauth_service import (
    consume_oauth_transaction,
    create_oauth_transaction,
    invalidate_oauth_transaction,
    verify_google_id_token,
)
from app.services.session_service import create_session, invalidate_session, refresh_session
from app.services.user_service import upsert_google_user
from app.utils.errors import AuthenticationError

logger = logging.getLogger(__name__)


def start_google_oauth() -> dict[str, str]:
    """Create a fresh OAuth state and nonce pair."""
    return create_oauth_transaction()


def authenticate_with_google(
    payload: dict[str, Any],
    *,
    expected_state_cookie: str | None = None,
    ip_address: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    """Handle Google OAuth sign-in, cancellation, verification, user upsert, and session creation."""
    state = payload.get("state")

    if payload.get("cancelled") is True or payload.get("error") == "access_denied":
        invalidate_oauth_transaction(state)
        logger.info("Security event: Google OAuth flow cancelled by user")
        raise AuthenticationError(
            message="Google sign-in was cancelled.",
            code="AUTH_CANCELLED",
        )

    if expected_state_cookie and state != expected_state_cookie:
        logger.warning("Security event: OAuth state cookie mismatch")
        raise AuthenticationError(
            message="Invalid OAuth state parameter.",
            code="INVALID_OAUTH_STATE",
        )

    expected_nonce = consume_oauth_transaction(state)
    token = payload.get("id_token") or payload.get("credential") or ""
    verified_claims = verify_google_id_token(token, expected_nonce=expected_nonce)

    user_doc, is_new_user = upsert_google_user(verified_claims)
    session_token, csrf_token, _ = create_session(
        user_doc["_id"],
        ip_address=ip_address,
        user_agent=user_agent,
    )

    logger.info(
        "Security event: user authenticated via Google OAuth",
        extra={"user_id": str(user_doc["_id"]), "is_new_user": is_new_user},
    )

    return {
        "user": serialize_user(user_doc, include_private=True),
        "is_new_user": is_new_user,
        "session_token": session_token,
        "csrf_token": csrf_token,
    }


def logout_session(raw_session_token: str | None) -> None:
    """Invalidate the current server-side session."""
    revoked = invalidate_session(raw_session_token)
    logger.info("Security event: user logged out", extra={"session_revoked": revoked})


def refresh_user_session(raw_session_token: str | None) -> tuple[str, str]:
    """Rotate and extend the active server-side session."""
    new_token, csrf_token, _ = refresh_session(raw_session_token)
    logger.info("Security event: user session refreshed")
    return new_token, csrf_token
