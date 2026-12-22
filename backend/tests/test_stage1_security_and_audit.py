"""Stage 1 engineering audit: security, IDOR, CSRF, headers, index guard, and validator tests."""

from __future__ import annotations

import mongomock
import pytest

from app.models.user_model import ensure_user_indexes
from app.services.auth_service import register_with_password, request_password_reset
from app.utils.db_indexes import clear_index_cache, ensure_indexes_once
from app.utils.errors import ValidationError
from app.utils.validators import parse_optional_int, validate_query_params


def _register_and_login(client, username: str, email: str, password: str = "StrongPass123"):
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "display_name": username,
        },
    )
    assert resp.status_code == 201
    data = resp.get_json()["data"]
    return data["user"], data["csrf_token"]


def test_protected_endpoints_reject_unauthenticated_requests(db_client):
    protected_gets = [
        "/api/auth/me",
        "/api/users/me",
        "/api/gist",
        "/api/wrapped",
        "/api/achievements",
        "/api/quizzes/rooms",
        "/api/admin/overview",
    ]
    for path in protected_gets:
        res = db_client.get(path)
        assert res.status_code == 401, f"Expected 401 on {path}, got {res.status_code}"


def test_idor_and_admin_rbac_enforcement(db_app, db_client):
    user_a, csrf_a = _register_and_login(db_client, "audit_user_a", "audita@example.com")
    with db_app.app_context():
        user_b_result = register_with_password(
            {
                "username": "audit_user_b",
                "email": "auditb@example.com",
                "password": "StrongPass123",
                "display_name": "Audit B",
            }
        )
        user_b_id = user_b_result["user"]["id"]

    # Cross-user recommendation access must be forbidden
    rec_res = db_client.get(f"/api/users/{user_b_id}/recommendations")
    assert rec_res.status_code == 403

    # Cross-user profile update must be forbidden
    put_res = db_client.put(
        f"/api/users/{user_b_id}/profile",
        json={"bio": "tampered"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert put_res.status_code == 403

    # Non-admin user must be forbidden from admin endpoints
    admin_res = db_client.get("/api/admin/overview")
    assert admin_res.status_code == 403
    assert admin_res.get_json()["error"]["code"] == "FORBIDDEN_ROLE"


def test_csrf_required_on_state_changing_authenticated_requests(db_client):
    _user, csrf_token = _register_and_login(db_client, "csrf_user", "csrf@example.com")

    # Missing X-CSRF-Token must fail with 403
    missing_csrf = db_client.put("/api/users/profile", json={"bio": "hello"})
    assert missing_csrf.status_code == 403
    assert missing_csrf.get_json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Valid X-CSRF-Token succeeds
    valid_csrf = db_client.put(
        "/api/users/profile",
        json={"display_name": "CSRF User", "bio": "hello"},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert valid_csrf.status_code == 200


def test_security_headers_and_auth_no_store_cache_control(db_client):
    health_res = db_client.get("/api/health")
    assert health_res.headers.get("X-Content-Type-Options") == "nosniff"
    assert health_res.headers.get("X-Frame-Options") == "DENY"
    assert health_res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "default-src 'none'" in (health_res.headers.get("Content-Security-Policy") or "")

    auth_res = db_client.get("/api/auth/me")
    assert "no-store" in (auth_res.headers.get("Cache-Control") or "")


def test_password_reset_does_not_leak_dev_token_in_production(db_app):
    with db_app.app_context():
        register_with_password(
            {
                "username": "prod_reset_user",
                "email": "prodreset@example.com",
                "password": "StrongPass123",
                "display_name": "Prod Reset",
            }
        )
        original_testing = db_app.config.get("TESTING")
        original_env = db_app.config.get("ENV_NAME")
        try:
            db_app.config["TESTING"] = False
            db_app.config["ENV_NAME"] = "production"
            res = request_password_reset("prodreset@example.com")
            assert res["reset_requested"] is True
            assert "dev_reset_token" not in res
        finally:
            db_app.config["TESTING"] = original_testing
            db_app.config["ENV_NAME"] = original_env


def test_ensure_indexes_once_memoizes_per_db_and_clears():
    clear_index_cache()
    db = mongomock.MongoClient()["audit_index_db"]
    calls = {"count": 0}

    def _create(target_db):
        calls["count"] += 1
        ensure_user_indexes(target_db)

    ensure_indexes_once(db, "test_group", _create)
    ensure_indexes_once(db, "test_group", _create)
    assert calls["count"] == 1

    clear_index_cache()
    ensure_indexes_once(db, "test_group", _create)
    assert calls["count"] == 2


def test_shared_query_validators_reject_nosql_and_bad_ints():
    with pytest.raises(ValidationError):
        validate_query_params({"$gt": "1"}, {"page"})
    with pytest.raises(ValidationError):
        validate_query_params({"unknown": "1"}, {"page"})
    assert parse_optional_int(" 42 ", "page") == 42
    assert parse_optional_int("   ", "page") is None
    with pytest.raises(ValidationError):
        parse_optional_int("abc", "page")


def test_admin_user_inspect_endpoint_returns_safe_details_and_enforces_auth(db_app, db_client):
    from app.services.auth_service import bootstrap_admin_user

    reg = db_client.post(
        "/api/auth/register",
        json={
            "username": "inspect_target",
            "email": "inspect_target@example.com",
            "password": "TargetPass123",
            "display_name": "Inspect Target",
        },
    )
    assert reg.status_code == 201
    target_id = reg.get_json()["data"]["user"]["id"]

    # Regular user must be rejected with 403
    assert db_client.get(f"/api/admin/users/{target_id}").status_code == 403

    with db_app.app_context():
        bootstrap_admin_user(
            username="inspect_admin",
            email="inspect_admin@example.com",
            password="AdminPassword123",
            display_name="Inspect Admin",
        )
    login_res = db_client.post(
        "/api/auth/admin/login",
        json={"identifier": "inspect_admin", "password": "AdminPassword123"},
    )
    assert login_res.status_code == 200

    res = db_client.get(f"/api/admin/users/{target_id}")
    assert res.status_code == 200
    payload = res.get_json()["data"]
    assert payload["user"]["username"] == "inspect_target"
    assert payload["user"]["role"] == "user"
    assert payload["user"]["account_status"] == "active"
    assert "created_at" in payload["user"]
    assert "activity_summary" in payload
    assert payload["activity_summary"]["watched_count"] == 0
    assert "password_hash" not in payload["user"]
    assert "TargetPass123" not in res.get_data(as_text=True)


def test_admin_catalog_inspect_movie_tv_errors_and_timeouts(db_app, db_client, monkeypatch):
    from unittest.mock import MagicMock
    from app.services.auth_service import bootstrap_admin_user
    from app.utils.errors import AppError, NotFoundError

    with db_app.app_context():
        bootstrap_admin_user(
            username="catalog_admin",
            email="catalog_admin@example.com",
            password="AdminPassword123",
            display_name="Catalog Admin",
        )
    login_res = db_client.post(
        "/api/auth/admin/login",
        json={"identifier": "catalog_admin", "password": "AdminPassword123"},
    )
    assert login_res.status_code == 200

    # Valid movie inspection
    monkeypatch.setattr(
        "app.services.tmdb_service.get_movie_details",
        lambda tid: {
            "id": tid,
            "title": "Inception",
            "release_date": "2010-07-16",
            "status": "Released",
            "vote_average": 8.4,
            "genres": [{"id": 28, "name": "Action"}],
        },
    )
    movie_res = db_client.get("/api/admin/catalog/inspect?tmdb_id=27205&media_type=movie")
    assert movie_res.status_code == 200
    assert movie_res.get_json()["data"]["title"] == "Inception"
    assert movie_res.get_json()["data"]["media_type"] == "movie"

    # Valid TV inspection
    monkeypatch.setattr(
        "app.services.tmdb_service.get_tv_details",
        lambda tid: {
            "id": tid,
            "name": "Blade Runner 2099",
            "first_air_date": "2026-12-01",
            "status": "In Production",
            "vote_average": 0.0,
            "genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}],
        },
    )
    tv_res = db_client.get("/api/admin/catalog/inspect?tmdb_id=171802&media_type=tv")
    assert tv_res.status_code == 200
    assert tv_res.get_json()["data"]["title"] == "Blade Runner 2099"
    assert tv_res.get_json()["data"]["media_type"] == "tv"

    # Invalid ID -> 400
    bad_res = db_client.get("/api/admin/catalog/inspect?tmdb_id=abc&media_type=movie")
    assert bad_res.status_code == 400

    # Not found -> 404
    def _not_found(_tid):
        raise NotFoundError(message="TMDB title not found.")

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", _not_found)
    nf_res = db_client.get("/api/admin/catalog/inspect?tmdb_id=999999999&media_type=movie")
    assert nf_res.status_code == 404

    # Timeout -> 504 TMDB_TIMEOUT
    def _timeout(_tid):
        raise AppError(message="TMDB request timed out.", status_code=504, code="TMDB_TIMEOUT")

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", _timeout)
    to_res = db_client.get("/api/admin/catalog/inspect?tmdb_id=27205&media_type=movie")
    assert to_res.status_code == 504
    assert to_res.get_json()["error"]["code"] == "TMDB_TIMEOUT"

    # Featured catalog remains untouched
    feat_res = db_client.get("/api/admin/catalog/featured")
    assert feat_res.status_code == 200
    assert feat_res.get_json()["data"]["editor_picks"] == []
    assert feat_res.get_json()["data"]["talk_of_the_town"] == []
