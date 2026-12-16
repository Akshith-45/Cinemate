"""Authentication API routes (Google OAuth 2.0, session lifecycle, logout)."""

from __future__ import annotations

from flask import Blueprint, current_app, g, make_response, request

from app.middleware import require_auth
from app.models import serialize_user
from app.services.auth_service import (
    authenticate_with_google,
    logout_session,
    refresh_user_session,
    start_google_oauth,
)
from app.services.session_service import (
    clear_auth_cookies,
    set_auth_cookies,
    should_renew_session,
)
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.get("/google/init")
@rate_limit("auth_google_init")
def init_google_oauth():
    """GET /api/auth/google/init - Issue single-use OAuth state and nonce."""
    tx = start_google_oauth()
    client_id = str(current_app.config.get("GOOGLE_CLIENT_ID", "")).strip()

    resp, status = success_response(
        data={
            "state": tx["state"],
            "nonce": tx["nonce"],
            "google_client_id": client_id,
            "configured": bool(client_id),
        },
        message="Google OAuth challenge generated.",
        status_code=200,
    )

    oauth_cookie = str(current_app.config.get("OAUTH_COOKIE_NAME", "cm_oauth_tx"))
    ttl = int(current_app.config.get("OAUTH_STATE_TTL_SECONDS", 600))
    secure = bool(current_app.config.get("COOKIE_SECURE", False))
    samesite = str(current_app.config.get("COOKIE_SAMESITE", "Lax"))

    response = make_response(resp, status)
    response.set_cookie(
        oauth_cookie,
        value=tx["state"],
        max_age=ttl,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    return response


@auth_bp.post("/google")
@rate_limit("auth_google_login")
def google_login():
    """POST /api/auth/google - Verify Google ID token, register/login user, and start session."""
    payload = validate_json_body(
        request,
        allowed_fields={"id_token", "credential", "state", "cancelled", "error"},
    )

    oauth_cookie_name = str(current_app.config.get("OAUTH_COOKIE_NAME", "cm_oauth_tx"))
    expected_state_cookie = request.cookies.get(oauth_cookie_name)

    result = authenticate_with_google(
        payload,
        expected_state_cookie=expected_state_cookie,
        ip_address=request.remote_addr or "",
        user_agent=request.headers.get("User-Agent", ""),
    )

    status_code = 201 if result["is_new_user"] else 200
    message = (
        "Account registered and signed in with Google."
        if result["is_new_user"]
        else "Signed in with Google."
    )
    resp, status = success_response(
        data={
            "user": result["user"],
            "is_new_user": result["is_new_user"],
            "csrf_token": result["csrf_token"],
        },
        message=message,
        status_code=status_code,
    )

    response = make_response(resp, status)
    set_auth_cookies(response, result["session_token"], result["csrf_token"])
    response.delete_cookie(
        oauth_cookie_name,
        path="/",
        samesite=str(current_app.config.get("COOKIE_SAMESITE", "Lax")),
        secure=bool(current_app.config.get("COOKIE_SECURE", False)),
    )
    return response


@auth_bp.post("/logout")
@require_auth
def logout():
    """POST /api/auth/logout - Invalidate server-side session and clear cookies."""
    logout_session(g.raw_session_token)
    resp, status = success_response(
        data={"logged_out": True},
        message="Signed out successfully.",
        status_code=200,
    )
    response = make_response(resp, status)
    clear_auth_cookies(response)
    return response


@auth_bp.get("/me")
@require_auth
def get_current_user():
    """GET /api/auth/me - Return the authenticated user's profile and session status."""
    session_doc = g.current_session
    return success_response(
        data={
            "user": serialize_user(g.current_user, include_private=True),
            "csrf_token": str(session_doc.get("csrf_token", "")),
            "session": {
                "expires_at": session_doc["expires_at"].isoformat(),
                "needs_refresh": should_renew_session(session_doc),
            },
        },
        message="Authenticated user retrieved.",
        status_code=200,
    )


@auth_bp.post("/refresh")
@require_auth
@rate_limit("auth_refresh")
def refresh():
    """POST /api/auth/refresh - Rotate session token and extend expiration."""
    new_session_token, csrf_token = refresh_user_session(g.raw_session_token)
    resp, status = success_response(
        data={
            "user": serialize_user(g.current_user, include_private=True),
            "csrf_token": csrf_token,
            "session_renewed": True,
        },
        message="Session renewed.",
        status_code=200,
    )
    response = make_response(resp, status)
    set_auth_cookies(response, new_session_token, csrf_token)
    return response
