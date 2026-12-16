"""Google OAuth 2.0 state/nonce lifecycle and ID token verification service."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from flask import current_app
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.extensions import mongo
from app.models import OAUTH_TX_COLLECTION, ensure_auth_indexes, utc_now
from app.utils.errors import AppError, AuthenticationError, ConfigurationError

logger = logging.getLogger(__name__)

VALID_GOOGLE_ISSUERS: frozenset[str] = frozenset(
    {"accounts.google.com", "https://accounts.google.com"}
)


def _hash_value(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def create_oauth_transaction() -> dict[str, str]:
    """Generate and persist a single-use cryptographic OAuth state and nonce."""
    db = mongo.get_db()
    ensure_auth_indexes(db)

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    ttl_seconds = int(current_app.config.get("OAUTH_STATE_TTL_SECONDS", 600))
    now = utc_now()

    db[OAUTH_TX_COLLECTION].insert_one(
        {
            "state_hash": _hash_value(state),
            "nonce": nonce,
            "created_at": now,
            "expires_at": now + timedelta(seconds=ttl_seconds),
        }
    )

    return {"state": state, "nonce": nonce}


def consume_oauth_transaction(state: str | None) -> str:
    """Atomically consume a single-use OAuth state and return its bound nonce."""
    if not isinstance(state, str) or not state.strip():
        raise AuthenticationError(
            message="Missing OAuth state parameter.",
            code="INVALID_OAUTH_STATE",
        )

    db = mongo.get_db()
    record = db[OAUTH_TX_COLLECTION].find_one_and_delete(
        {"state_hash": _hash_value(state.strip())}
    )

    if not record:
        logger.warning("Security event: invalid or replayed OAuth state")
        raise AuthenticationError(
            message="Invalid or expired OAuth state.",
            code="INVALID_OAUTH_STATE",
        )

    expires_at = _as_utc(record["expires_at"])
    if expires_at <= utc_now():
        logger.warning("Security event: expired OAuth state")
        raise AuthenticationError(
            message="OAuth authentication session has expired. Please try again.",
            code="EXPIRED_OAUTH_STATE",
        )

    return str(record["nonce"])


def invalidate_oauth_transaction(state: str | None) -> None:
    """Discard an OAuth transaction when authentication is cancelled."""
    if isinstance(state, str) and state.strip():
        db = mongo.get_db()
        db[OAUTH_TX_COLLECTION].delete_one({"state_hash": _hash_value(state.strip())})


def verify_google_id_token(token: str, expected_nonce: str) -> dict[str, Any]:
    """Verify Google ID token signature, issuer, audience, expiry, email_verified, and nonce."""
    client_id = str(current_app.config.get("GOOGLE_CLIENT_ID", "")).strip()
    if not client_id:
        raise ConfigurationError(
            message="Google OAuth is not configured on the server (GOOGLE_CLIENT_ID missing)."
        )

    if not isinstance(token, str) or not token.strip():
        raise AuthenticationError(
            message="Google ID token is required.",
            code="INVALID_GOOGLE_TOKEN",
        )

    try:
        claims = google_id_token.verify_oauth2_token(
            token.strip(),
            google_requests.Request(),
            audience=client_id,
        )
    except TransportError as exc:
        logger.error(
            "Security event: Google verification transport failure",
            extra={"error_type": type(exc).__name__},
        )
        raise AppError(
            message="Google authentication verification service is temporarily unavailable. Please try again.",
            status_code=503,
            code="GOOGLE_VERIFICATION_UNAVAILABLE",
        ) from exc
    except (GoogleAuthError, ValueError) as exc:
        logger.warning(
            "Security event: Google ID token verification failed",
            extra={"error_type": type(exc).__name__},
        )
        message = str(exc).lower()
        if "expired" in message or "too late" in message:
            raise AuthenticationError(
                message="Google authentication token has expired. Please sign in again.",
                code="EXPIRED_GOOGLE_TOKEN",
            ) from exc
        raise AuthenticationError(
            message="Invalid Google authentication token.",
            code="INVALID_GOOGLE_TOKEN",
        ) from exc

    if not isinstance(claims, dict):
        raise AuthenticationError(
            message="Invalid Google authentication token claims.",
            code="INVALID_GOOGLE_TOKEN",
        )

    issuer = claims.get("iss")
    if issuer not in VALID_GOOGLE_ISSUERS:
        logger.warning("Security event: Google token issuer mismatch")
        raise AuthenticationError(
            message="Invalid Google token issuer.",
            code="INVALID_GOOGLE_TOKEN",
        )

    audience = claims.get("aud")
    if audience != client_id:
        logger.warning("Security event: Google token audience mismatch")
        raise AuthenticationError(
            message="Invalid Google token audience.",
            code="INVALID_GOOGLE_TOKEN",
        )

    exp = claims.get("exp")
    if isinstance(exp, (int, float)) and exp <= utc_now().timestamp():
        logger.warning("Security event: Google token expired in claims check")
        raise AuthenticationError(
            message="Google authentication token has expired.",
            code="EXPIRED_GOOGLE_TOKEN",
        )

    if claims.get("email_verified") is not True:
        logger.warning("Security event: unverified Google email rejected")
        raise AuthenticationError(
            message="Your Google account email must be verified to sign in.",
            code="UNVERIFIED_EMAIL",
        )

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
        logger.warning("Security event: Google token nonce mismatch")
        raise AuthenticationError(
            message="Invalid OAuth nonce. Please restart sign-in.",
            code="INVALID_OAUTH_NONCE",
        )

    google_id = str(claims.get("sub", "")).strip()
    email = str(claims.get("email", "")).strip().lower()
    if not google_id or not email:
        raise AuthenticationError(
            message="Google token is missing required identity claims.",
            code="INVALID_GOOGLE_TOKEN",
        )

    return {
        "google_id": google_id,
        "email": email,
        "email_verified": True,
        "name": str(claims.get("name") or email.split("@")[0]).strip(),
        "picture": str(claims.get("picture") or "").strip(),
    }
