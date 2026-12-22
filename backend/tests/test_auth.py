"""Integration tests for Google OAuth 2.0, sessions, CSRF, rate limiting, and logout."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from google.auth.exceptions import InvalidValue, TransportError

from app.extensions import mongo
from app.models import SESSION_COLLECTION, USER_COLLECTION


def _start_oauth_challenge(client):
    res = client.get("/api/auth/google/init")
    assert res.status_code == 200
    data = res.get_json()["data"]
    return data["state"], data["nonce"]


def _login_with_mock_google(
    client,
    monkeypatch,
    *,
    sub: str = "google-sub-123",
    email: str = "alice@example.com",
    email_verified: bool = True,
    name: str = "Alice Doe",
    iss: str = "https://accounts.google.com",
    aud: str = "test-google-client-id.apps.googleusercontent.com",
    exp_offset_seconds: int = 3600,
    override_nonce: str | None = None,
):
    state, nonce = _start_oauth_challenge(client)
    used_nonce = override_nonce if override_nonce is not None else nonce

    def fake_verify(token, request, audience=None):
        return {
            "sub": sub,
            "email": email,
            "email_verified": email_verified,
            "name": name,
            "picture": "https://lh3.googleusercontent.com/a/avatar.png",
            "iss": iss,
            "aud": aud,
            "exp": (datetime.now(timezone.utc) + timedelta(seconds=exp_offset_seconds)).timestamp(),
            "nonce": used_nonce,
        }

    monkeypatch.setattr("app.services.google_oauth_service.google_id_token.verify_oauth2_token", fake_verify)
    response = client.post(
        "/api/auth/google",
        json={"id_token": "mock-google-id-token", "state": state},
    )
    return response, state, nonce


def test_successful_google_login_registration_and_existing_login(db_client, monkeypatch):
    # First sign-in registers new user (201)
    res1, _, _ = _login_with_mock_google(db_client, monkeypatch)
    assert res1.status_code == 201
    body1 = res1.get_json()
    assert body1["data"]["is_new_user"] is True
    assert body1["data"]["user"]["email"] == "alice@example.com"
    assert body1["data"]["user"]["onboarding_completed"] is False
    assert "csrf_token" in body1["data"]

    set_cookies = res1.headers.getlist("Set-Cookie")
    session_cookie_header = next(c for c in set_cookies if c.startswith("cm_session="))
    assert "HttpOnly" in session_cookie_header

    # /api/auth/me works with HttpOnly cookie
    me_res = db_client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.get_json()["data"]["user"]["email"] == "alice@example.com"

    # Second sign-in logs in existing user without creating duplicates (200)
    res2, _, _ = _login_with_mock_google(db_client, monkeypatch)
    assert res2.status_code == 200
    assert res2.get_json()["data"]["is_new_user"] is False

    db = mongo.get_db()
    assert db[USER_COLLECTION].count_documents({"email": "alice@example.com"}) == 1


def test_duplicate_account_prevention_and_safe_linking(db_client, monkeypatch):
    db = mongo.get_db()
    # Pre-existing user with verified email and no google_id yet
    db[USER_COLLECTION].insert_one(
        {
            "google_id": "",
            "email": "bob@example.com",
            "email_verified": True,
            "display_name": "Bob",
            "profile_picture_url": "",
            "bio": "",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
            "account_status": "active",
            "role": "user",
            "privacy_settings": {"profile_visibility": "public"},
            "preferred_language": "en",
            "preferred_country": "US",
            "onboarding_completed": False,
        }
    )

    # First login links google_id safely
    res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        sub="google-sub-bob",
        email="bob@example.com",
        name="Bob",
    )
    assert res.status_code == 200
    assert db[USER_COLLECTION].count_documents({"email": "bob@example.com"}) == 1

    # Attempt with same email but DIFFERENT google_id is blocked (409)
    conflict_res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        sub="google-sub-attacker",
        email="bob@example.com",
        name="Bob",
    )
    assert conflict_res.status_code == 409
    assert conflict_res.get_json()["error"]["code"] == "ACCOUNT_CONFLICT"


def test_invalid_expired_unverified_and_cancelled_google_auth(db_client, monkeypatch):
    # Invalid Google token signature (ValueError)
    state, _ = _start_oauth_challenge(db_client)
    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: (_ for _ in ()).throw(ValueError("Invalid token signature")),
    )
    bad_sig = db_client.post("/api/auth/google", json={"id_token": "bad", "state": state})
    assert bad_sig.status_code == 401
    assert bad_sig.get_json()["error"]["code"] == "INVALID_GOOGLE_TOKEN"

    # Invalid Google token (GoogleAuthError subclass)
    state2, _ = _start_oauth_challenge(db_client)
    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: (_ for _ in ()).throw(InvalidValue("Wrong number of segments in token")),
    )
    bad_val = db_client.post("/api/auth/google", json={"id_token": "bad", "state": state2})
    assert bad_val.status_code == 401
    assert bad_val.get_json()["error"]["code"] == "INVALID_GOOGLE_TOKEN"

    # Reusing the same single-use state fails
    replay = db_client.post("/api/auth/google", json={"id_token": "bad", "state": state})
    assert replay.status_code == 401
    assert replay.get_json()["error"]["code"] == "INVALID_OAUTH_STATE"

    # Expired token
    expired_res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        exp_offset_seconds=-60,
    )
    assert expired_res.status_code == 401
    assert expired_res.get_json()["error"]["code"] == "EXPIRED_GOOGLE_TOKEN"

    # Unverified email
    unverified_res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        email_verified=False,
    )
    assert unverified_res.status_code == 401
    assert unverified_res.get_json()["error"]["code"] == "UNVERIFIED_EMAIL"

    # Nonce mismatch
    bad_nonce_res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        override_nonce="wrong-nonce",
    )
    assert bad_nonce_res.status_code == 401
    assert bad_nonce_res.get_json()["error"]["code"] == "INVALID_OAUTH_NONCE"

    # Wrong issuer
    bad_iss_res, _, _ = _login_with_mock_google(
        db_client,
        monkeypatch,
        iss="https://evil.example.com",
    )
    assert bad_iss_res.status_code == 401

    # Cancelled authentication
    cancel_state, _ = _start_oauth_challenge(db_client)
    cancel_res = db_client.post(
        "/api/auth/google",
        json={"state": cancel_state, "cancelled": True},
    )
    assert cancel_res.status_code == 401
    assert cancel_res.get_json()["error"]["code"] == "AUTH_CANCELLED"


def test_google_transport_error_returns_503_without_leaking_details(db_client, monkeypatch):
    state, _ = _start_oauth_challenge(db_client)
    sensitive_cert_detail = "internal-proxy-ca-cn=corp-root.internal"

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: (_ for _ in ()).throw(
            TransportError(f"CERTIFICATE_VERIFY_FAILED: {sensitive_cert_detail}")
        ),
    )

    response = db_client.post("/api/auth/google", json={"id_token": "mock-token", "state": state})
    assert response.status_code == 503

    raw_body = response.get_data(as_text=True)
    assert sensitive_cert_detail not in raw_body
    assert "CERTIFICATE_VERIFY_FAILED" not in raw_body
    assert "Traceback" not in raw_body

    payload = response.get_json()
    assert payload["error"]["code"] == "GOOGLE_VERIFICATION_UNAVAILABLE"


def test_logout_invalidates_session_and_refresh_rotates_token(db_client, monkeypatch):
    res, _, _ = _login_with_mock_google(db_client, monkeypatch)
    assert res.status_code == 201
    csrf = res.get_json()["data"]["csrf_token"]

    old_cookie = db_client.get_cookie("cm_session").value

    # Refresh rotates session token
    refresh_res = db_client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert refresh_res.status_code == 200
    new_cookie = db_client.get_cookie("cm_session").value
    assert new_cookie != old_cookie

    # Logout invalidates server-side session
    logout_res = db_client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout_res.status_code == 200

    # Replaying invalidated token fails
    db_client.set_cookie("cm_session", new_cookie)
    me_after_logout = db_client.get("/api/auth/me")
    assert me_after_logout.status_code == 401


def test_expired_session_rejected_and_secure_cookie_flag(db_app, db_client, monkeypatch):
    # Verify COOKIE_SECURE=True marks session & csrf cookies as Secure
    db_app.config["COOKIE_SECURE"] = True
    res, _, _ = _login_with_mock_google(db_client, monkeypatch, sub="sub-exp", email="exp@example.com")
    assert res.status_code == 201
    set_cookies = res.headers.getlist("Set-Cookie")
    session_hdr = next(c for c in set_cookies if c.startswith("cm_session="))
    csrf_hdr = next(c for c in set_cookies if c.startswith("cm_csrf="))
    assert "HttpOnly" in session_hdr
    assert "Secure" in session_hdr
    assert "Secure" in csrf_hdr

    # Force server-side session expiration in DB and confirm 401
    db = mongo.get_db()
    db[SESSION_COLLECTION].update_many(
        {},
        {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=5)}},
    )
    expired_me = db_client.get("/api/auth/me")
    assert expired_me.status_code == 401


def test_auth_rate_limiting(db_app, db_client):
    db_app.config["AUTH_RATE_LIMIT_MAX"] = 2
    db_app.config["AUTH_RATE_LIMIT_WINDOW_SECONDS"] = 60

    assert db_client.get("/api/auth/google/init").status_code == 200
    assert db_client.get("/api/auth/google/init").status_code == 200

    limited = db_client.get("/api/auth/google/init")
    assert limited.status_code == 429
    assert limited.get_json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "Retry-After" in limited.headers


def test_login_accepts_single_leading_at_username_and_preserves_email(db_client):
    reg = db_client.post(
        "/api/auth/register",
        json={
            "username": "cine_fan",
            "email": "cine_fan@example.com",
            "password": "StrongPassword123!",
            "display_name": "Cine Fan",
        },
    )
    assert reg.status_code == 201

    for valid_identifier in ("cine_fan", "@cine_fan", "  @Cine_Fan  ", "cine_fan@example.com"):
        res = db_client.post(
            "/api/auth/login",
            json={"identifier": valid_identifier, "password": "StrongPassword123!"},
        )
        assert res.status_code == 200, f"Failed for identifier={valid_identifier!r}"
        body = res.get_json()
        assert body["data"]["user"]["username"] == "cine_fan"
        assert body["data"]["user"]["email"] == "cine_fan@example.com"

    for invalid_identifier in ("@@cine_fan", "@cine_fan@example.com", "@"):
        bad = db_client.post(
            "/api/auth/login",
            json={"identifier": invalid_identifier, "password": "StrongPassword123!"},
        )
        assert bad.status_code == 401
        assert bad.get_json()["error"]["code"] == "INVALID_CREDENTIALS"

    reset_res = db_client.post(
        "/api/auth/password-reset/request",
        json={"identifier": "@cine_fan"},
    )
    assert reset_res.status_code == 200
    assert reset_res.get_json()["data"]["reset_requested"] is True
