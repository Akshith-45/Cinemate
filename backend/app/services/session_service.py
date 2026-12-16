"""Server-side session lifecycle and HttpOnly cookie management service."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from flask import Response, current_app

from app.extensions import mongo
from app.models import SESSION_COLLECTION, ensure_auth_indexes, utc_now
from app.utils.errors import AuthenticationError

logger = logging.getLogger(__name__)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def create_session(
    user_id: ObjectId | str,
    *,
    ip_address: str = "",
    user_agent: str = "",
) -> tuple[str, str, dict[str, Any]]:
    """Create and persist a new server-side authenticated session."""
    db = mongo.get_db()
    ensure_auth_indexes(db)

    raw_session_token = secrets.token_urlsafe(48)
    csrf_token = secrets.token_urlsafe(32)
    ttl_seconds = int(current_app.config.get("SESSION_TTL_SECONDS", 604800))
    now = utc_now()

    session_doc: dict[str, Any] = {
        "token_hash": _hash_token(raw_session_token),
        "user_id": ObjectId(user_id) if not isinstance(user_id, ObjectId) else user_id,
        "csrf_token": csrf_token,
        "created_at": now,
        "last_seen_at": now,
        "expires_at": now + timedelta(seconds=ttl_seconds),
        "revoked_at": None,
        "ip_address": ip_address[:64] if ip_address else "",
        "user_agent": user_agent[:256] if user_agent else "",
    }
    result = db[SESSION_COLLECTION].insert_one(session_doc)
    session_doc["_id"] = result.inserted_id
    return raw_session_token, csrf_token, session_doc


def get_active_session(raw_token: str | None) -> dict[str, Any] | None:
    """Look up a non-revoked, non-expired server-side session by raw cookie token."""
    if not isinstance(raw_token, str) or not raw_token.strip():
        return None

    db = mongo.get_db()
    session_doc = db[SESSION_COLLECTION].find_one({"token_hash": _hash_token(raw_token.strip())})
    if not session_doc:
        return None

    if session_doc.get("revoked_at") is not None:
        return None

    expires_at = _as_utc(session_doc["expires_at"])
    if expires_at <= utc_now():
        return None

    return session_doc


def should_renew_session(session_doc: dict[str, Any]) -> bool:
    """Return True if the session's remaining lifetime is below the renewal threshold."""
    threshold = int(current_app.config.get("SESSION_REFRESH_THRESHOLD_SECONDS", 86400))
    expires_at = _as_utc(session_doc["expires_at"])
    remaining = (expires_at - utc_now()).total_seconds()
    return remaining <= threshold


def refresh_session(raw_token: str | None) -> tuple[str, str, dict[str, Any]]:
    """Rotate the session token and extend expiration on the server."""
    session_doc = get_active_session(raw_token)
    if not session_doc:
        raise AuthenticationError(
            message="Session is invalid or expired.",
            code="SESSION_EXPIRED",
        )

    db = mongo.get_db()
    new_raw_token = secrets.token_urlsafe(48)
    ttl_seconds = int(current_app.config.get("SESSION_TTL_SECONDS", 604800))
    now = utc_now()
    new_expires_at = now + timedelta(seconds=ttl_seconds)

    db[SESSION_COLLECTION].update_one(
        {"_id": session_doc["_id"], "revoked_at": None},
        {
            "$set": {
                "token_hash": _hash_token(new_raw_token),
                "last_seen_at": now,
                "expires_at": new_expires_at,
            }
        },
    )
    session_doc["expires_at"] = new_expires_at
    session_doc["last_seen_at"] = now
    return new_raw_token, str(session_doc["csrf_token"]), session_doc


def invalidate_session(raw_token: str | None) -> bool:
    """Invalidate a single server-side session immediately."""
    if not isinstance(raw_token, str) or not raw_token.strip():
        return False

    db = mongo.get_db()
    res = db[SESSION_COLLECTION].update_one(
        {"token_hash": _hash_token(raw_token.strip()), "revoked_at": None},
        {"$set": {"revoked_at": utc_now()}},
    )
    return res.modified_count > 0


def invalidate_all_user_sessions(user_id: ObjectId | str) -> int:
    """Revoke every active session belonging to a user."""
    db = mongo.get_db()
    oid = ObjectId(user_id) if not isinstance(user_id, ObjectId) else user_id
    res = db[SESSION_COLLECTION].update_many(
        {"user_id": oid, "revoked_at": None},
        {"$set": {"revoked_at": utc_now()}},
    )
    return int(res.modified_count)


def verify_csrf_tokens(session_doc: dict[str, Any], cookie_csrf: str | None, header_csrf: str | None) -> bool:
    """Verify double-submit CSRF cookie and header against the server session token."""
    expected = str(session_doc.get("csrf_token", ""))
    if not expected or not cookie_csrf or not header_csrf:
        return False
    return hmac.compare_digest(expected, cookie_csrf) and hmac.compare_digest(expected, header_csrf)


def set_auth_cookies(
    response: Response,
    session_token: str,
    csrf_token: str,
) -> None:
    """Attach HttpOnly session cookie and readable CSRF cookie to a response."""
    session_cookie = str(current_app.config.get("SESSION_COOKIE_NAME", "cm_session"))
    csrf_cookie = str(current_app.config.get("CSRF_COOKIE_NAME", "cm_csrf"))
    max_age = int(current_app.config.get("SESSION_TTL_SECONDS", 604800))
    secure = bool(current_app.config.get("COOKIE_SECURE", False))
    samesite = str(current_app.config.get("COOKIE_SAMESITE", "Lax"))

    response.set_cookie(
        session_cookie,
        value=session_token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        csrf_cookie,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    """Clear authentication and CSRF cookies from the client."""
    session_cookie = str(current_app.config.get("SESSION_COOKIE_NAME", "cm_session"))
    csrf_cookie = str(current_app.config.get("CSRF_COOKIE_NAME", "cm_csrf"))
    secure = bool(current_app.config.get("COOKIE_SECURE", False))
    samesite = str(current_app.config.get("COOKIE_SAMESITE", "Lax"))

    response.delete_cookie(session_cookie, path="/", samesite=samesite, secure=secure)
    response.delete_cookie(csrf_cookie, path="/", samesite=samesite, secure=secure)
