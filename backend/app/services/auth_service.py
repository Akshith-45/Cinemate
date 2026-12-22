"""Authentication orchestration service combining Google OAuth, password auth, and sessions."""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Any

from flask import current_app, has_app_context
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import mongo
from app.models import (
    PASSWORD_RESET_COLLECTION,
    SESSION_COLLECTION,
    SYSTEM_SETTINGS_COLLECTION,
    USER_COLLECTION,
    build_new_password_user_document,
    ensure_password_reset_indexes,
    ensure_user_indexes,
    serialize_user,
    utc_now,
)
from app.services.google_oauth_service import (
    consume_oauth_transaction,
    create_oauth_transaction,
    invalidate_oauth_transaction,
    verify_google_id_token,
)
from app.services.session_service import create_session, invalidate_session, refresh_session
from app.services.user_service import upsert_google_user
from app.utils.errors import AuthenticationError, AuthorizationError, ConflictError, ValidationError
from app.utils.validators import validate_display_name, validate_email, validate_password, validate_username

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


def _is_registration_enabled(db: Any) -> bool:
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return bool(doc.get("registration_enabled", True))


def register_with_password(
    payload: dict[str, Any],
    *,
    ip_address: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    """Register a new standard user with username, email, and hashed password."""
    db = mongo.get_db()
    if not _is_registration_enabled(db):
        raise AuthorizationError(
            message="New account registration is currently disabled.",
            code="REGISTRATION_DISABLED",
        )

    ensure_user_indexes(db)
    users = db[USER_COLLECTION]

    errors: dict[str, str] = {}
    cleaned_username = ""
    cleaned_email = ""
    cleaned_password = ""
    cleaned_display_name = ""

    try:
        cleaned_username = validate_username(payload.get("username"))
    except ValidationError as exc:
        errors.update(exc.errors or {"username": exc.message})

    try:
        cleaned_email = validate_email(payload.get("email"))
    except ValidationError as exc:
        errors.update(exc.errors or {"email": exc.message})

    try:
        cleaned_password = validate_password(payload.get("password"))
    except ValidationError as exc:
        errors.update(exc.errors or {"password": exc.message})

    raw_display_name = payload.get("display_name")
    if raw_display_name is not None and str(raw_display_name).strip():
        try:
            cleaned_display_name = validate_display_name(raw_display_name)
        except ValidationError as exc:
            errors.update(exc.errors or {"display_name": exc.message})
    elif cleaned_username:
        cleaned_display_name = cleaned_username

    if errors:
        raise ValidationError(message="Validation failed", errors=errors)

    if users.find_one({"email": cleaned_email}, {"_id": 1}):
        raise ConflictError(
            message="An account with this email already exists.",
            code="DUPLICATE_EMAIL",
            errors={"email": "An account with this email already exists."},
        )

    if users.find_one({"username_lower": cleaned_username.lower()}, {"_id": 1}):
        raise ConflictError(
            message="Username already exists.",
            code="USERNAME_TAKEN",
            errors={"username": "Username already exists."},
        )

    password_hash = generate_password_hash(cleaned_password, method="pbkdf2:sha256", salt_length=16)
    new_doc = build_new_password_user_document(
        username=cleaned_username,
        email=cleaned_email,
        password_hash=password_hash,
        display_name=cleaned_display_name,
        role="user",
    )

    try:
        insert_res = users.insert_one(new_doc)
    except DuplicateKeyError as exc:
        raise ConflictError(
            message="An account with this email or username already exists.",
            code="DUPLICATE_ACCOUNT",
        ) from exc

    new_doc["_id"] = insert_res.inserted_id
    session_token, csrf_token, _ = create_session(
        new_doc["_id"],
        ip_address=ip_address,
        user_agent=user_agent,
    )
    logger.info(
        "Security event: user registered with password",
        extra={"user_id": str(new_doc["_id"])},
    )
    return {
        "user": serialize_user(new_doc, include_private=True),
        "is_new_user": True,
        "session_token": session_token,
        "csrf_token": csrf_token,
    }


def _normalize_login_identifier(raw_identifier: str) -> tuple[str, bool]:
    """Normalize a login or password-reset identifier safely.

    Strips a single leading '@' for username handles (e.g. '@alice' -> 'alice')
    without altering stored usernames or email lookups.
    Returns (normalized_identifier, is_email).
    """
    cleaned = raw_identifier.strip()
    if cleaned.startswith("@"):
        candidate = cleaned[1:]
        if candidate and "@" not in candidate:
            return candidate, False
    return cleaned, "@" in cleaned


def login_with_password(
    payload: dict[str, Any],
    *,
    ip_address: str = "",
    user_agent: str = "",
    require_admin: bool = False,
) -> dict[str, Any]:
    """Authenticate a user (or administrator) using username/email and password."""
    raw_identifier = payload.get("identifier") or payload.get("username") or payload.get("email") or ""
    raw_password = payload.get("password") or ""

    if not isinstance(raw_identifier, str) or not raw_identifier.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"identifier": "Username or email is required."},
        )
    if not isinstance(raw_password, str) or not raw_password:
        raise ValidationError(
            message="Validation failed",
            errors={"password": "Password is required."},
        )

    identifier, is_email = _normalize_login_identifier(raw_identifier)
    db = mongo.get_db()
    users = db[USER_COLLECTION]

    if is_email:
        user_doc = users.find_one({"email": identifier.lower()})
    else:
        user_doc = users.find_one({"username_lower": identifier.lower()})

    if not user_doc:
        logger.warning("Security event: failed password login (unknown account)")
        raise AuthenticationError(
            message="Invalid username/email or password.",
            code="INVALID_CREDENTIALS",
        )

    stored_hash = user_doc.get("password_hash")
    if not stored_hash or not isinstance(stored_hash, str):
        raise AuthenticationError(
            message="This account uses Google Sign-In. Continue with Google or reset your password.",
            code="PASSWORD_NOT_SET",
        )

    if not check_password_hash(stored_hash, raw_password):
        logger.warning(
            "Security event: failed password login (bad password)",
            extra={"user_id": str(user_doc["_id"])},
        )
        raise AuthenticationError(
            message="Invalid username/email or password.",
            code="INVALID_CREDENTIALS",
        )

    if user_doc.get("account_status") != "active":
        raise AuthenticationError(
            message="This account is currently inactive or suspended.",
            code="ACCOUNT_INACTIVE",
        )

    if require_admin and user_doc.get("role") != "admin":
        logger.warning(
            "Security event: non-admin attempted admin login",
            extra={"user_id": str(user_doc["_id"]), "role": user_doc.get("role", "user")},
        )
        raise AuthorizationError(
            message="Administrator privileges are required.",
            code="FORBIDDEN_ADMIN_LOGIN",
        )

    session_token, csrf_token, _ = create_session(
        user_doc["_id"],
        ip_address=ip_address,
        user_agent=user_agent,
    )
    logger.info(
        "Security event: password login succeeded",
        extra={"user_id": str(user_doc["_id"]), "role": user_doc.get("role", "user")},
    )
    return {
        "user": serialize_user(user_doc, include_private=True),
        "session_token": session_token,
        "csrf_token": csrf_token,
    }


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def request_password_reset(identifier: Any) -> dict[str, Any]:
    """Create a short-lived password reset token without leaking account existence."""
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"identifier": "Enter your email address or username."},
        )
    cleaned, is_email = _normalize_login_identifier(identifier)
    db = mongo.get_db()
    ensure_password_reset_indexes(db)

    query = {"email": cleaned.lower()} if is_email else {"username_lower": cleaned.lower()}
    user_doc = db[USER_COLLECTION].find_one(query)

    result: dict[str, Any] = {
        "reset_requested": True,
        "expires_in_minutes": 15,
    }
    if not user_doc or user_doc.get("account_status") != "active":
        return result

    raw_token = secrets.token_urlsafe(32)
    now = utc_now()
    db[PASSWORD_RESET_COLLECTION].delete_many({"user_id": user_doc["_id"]})
    db[PASSWORD_RESET_COLLECTION].insert_one(
        {
            "user_id": user_doc["_id"],
            "token_hash": _hash_reset_token(raw_token),
            "used": False,
            "created_at": now,
            "expires_at": now + timedelta(minutes=15),
        }
    )
    logger.info(
        "Security event: password reset token generated",
        extra={"user_id": str(user_doc["_id"])},
    )

    if has_app_context():
        env_name = str(current_app.config.get("ENV_NAME", "")).lower()
        if current_app.config.get("TESTING") or env_name == "development":
            result["dev_reset_token"] = raw_token

    return result


def confirm_password_reset(token: Any, new_password: Any) -> dict[str, Any]:
    """Verify a password reset token, update password hash, and revoke existing sessions."""
    if not isinstance(token, str) or not token.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"token": "Reset token is required."},
        )
    cleaned_password = validate_password(new_password, field_name="new_password")
    db = mongo.get_db()
    ensure_password_reset_indexes(db)

    token_hash = _hash_reset_token(token.strip())
    now = utc_now()
    token_doc = db[PASSWORD_RESET_COLLECTION].find_one({"token_hash": token_hash})
    if not token_doc or token_doc.get("used"):
        raise AuthenticationError(
            message="Invalid or expired password reset token.",
            code="INVALID_RESET_TOKEN",
        )
    expires_at = token_doc.get("expires_at")
    if expires_at is not None:
        if expires_at.tzinfo is None:
            from datetime import timezone
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            raise AuthenticationError(
                message="Password reset token has expired.",
                code="EXPIRED_RESET_TOKEN",
            )

    new_hash = generate_password_hash(cleaned_password, method="pbkdf2:sha256", salt_length=16)
    db[USER_COLLECTION].update_one(
        {"_id": token_doc["user_id"]},
        {"$set": {"password_hash": new_hash, "updated_at": now}},
    )
    db[PASSWORD_RESET_COLLECTION].update_one(
        {"_id": token_doc["_id"]},
        {"$set": {"used": True, "used_at": now}},
    )
    db[SESSION_COLLECTION].delete_many({"user_id": token_doc["user_id"]})

    logger.info(
        "Security event: password reset completed and active sessions revoked",
        extra={"user_id": str(token_doc["user_id"])},
    )
    return {"password_updated": True}


def bootstrap_admin_user(
    *,
    username: str,
    email: str,
    password: str,
    display_name: str = "CineMate Admin",
) -> dict[str, Any]:
    """Create an initial administrator account securely (server-side / CLI only)."""
    db = mongo.get_db()
    ensure_user_indexes(db)
    users = db[USER_COLLECTION]

    cleaned_username = validate_username(username)
    cleaned_email = validate_email(email)
    cleaned_password = validate_password(password)
    cleaned_display = validate_display_name(display_name)

    existing = users.find_one(
        {"$or": [{"email": cleaned_email}, {"username_lower": cleaned_username.lower()}]}
    )
    password_hash = generate_password_hash(cleaned_password, method="pbkdf2:sha256", salt_length=16)
    now = utc_now()
    if existing:
        users.update_one(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "role": "admin",
                    "password_hash": password_hash,
                    "account_status": "active",
                    "onboarding_completed": True,
                    "updated_at": now,
                }
            },
        )
        updated = users.find_one({"_id": existing["_id"]})
        return serialize_user(updated or existing, include_private=True)

    doc = build_new_password_user_document(
        username=cleaned_username,
        email=cleaned_email,
        password_hash=password_hash,
        display_name=cleaned_display,
        role="admin",
    )
    res = users.insert_one(doc)
    doc["_id"] = res.inserted_id
    return serialize_user(doc, include_private=True)
