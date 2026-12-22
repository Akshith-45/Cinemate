"""Comprehensive verification of encrypted runtime API key management for Watchmode, TMDB, Gemini, and Groq."""

from __future__ import annotations

import logging
import threading
from unittest.mock import MagicMock

import mongomock
import pytest
import requests

from app import create_app
from app.extensions import mongo
from app.models.integration_config_model import INTEGRATION_CONFIGS_COLLECTION
from app.services import ai_provider_service
from app.services.auth_service import bootstrap_admin_user
from app.services.integration_config_service import (
    SUPPORTED_PROVIDERS,
    get_active_credential,
    invalidate_integration_cache,
    validate_and_update_integration,
)
from app.services.tmdb_service import _get_tmdb_settings
from app.services.watchmode_service import _get_watchmode_settings
from app.utils.credential_crypto import decrypt_credential, encrypt_credential, mask_credential
from app.utils.errors import ConfigurationError


def _create_admin_and_login(app, client):
    with app.app_context():
        bootstrap_admin_user(
            username="int_admin",
            email="int_admin@example.com",
            password="AdminPassword123",
            display_name="Integration Admin",
        )
    res = client.post(
        "/api/auth/admin/login",
        json={"identifier": "int_admin", "password": "AdminPassword123"},
    )
    assert res.status_code == 200
    return res.get_json()["data"]["csrf_token"]


def test_credential_crypto_roundtrip_and_missing_master_key():
    master = "super-strong-integration-master-key-32bytes"
    env = encrypt_credential("wm_live_secret_987654", master, key_version=2)
    assert env["alg"] == "AES-256-GCM"
    assert "wm_live_secret_987654" not in str(env)
    assert decrypt_credential(env, master) == "wm_live_secret_987654"
    assert mask_credential("wm_live_secret_987654") == "••••7654"

    with pytest.raises(ConfigurationError):
        encrypt_credential("wm_live_secret_987654", "short")

    with pytest.raises(ConfigurationError):
        decrypt_credential(env, "wrong-master-key-1234567890")


def test_integrations_endpoints_require_admin_role(db_app, db_client):
    assert db_client.get("/api/admin/integrations").status_code == 401

    reg = db_client.post(
        "/api/auth/register",
        json={
            "username": "non_admin_int",
            "email": "nonadmin_int@example.com",
            "password": "UserPass123",
            "display_name": "Regular",
        },
    )
    assert reg.status_code == 201
    csrf = reg.get_json()["data"]["csrf_token"]

    assert db_client.get("/api/admin/integrations").status_code == 403
    for provider in SUPPORTED_PROVIDERS:
        assert (
            db_client.post(
                f"/api/admin/integrations/{provider}/validate-update",
                json={"api_key": "candidate_key"},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 403
        )


@pytest.mark.parametrize(
    ("provider", "env_key", "initial_val", "new_val"),
    [
        ("watchmode", "WATCHMODE_API_KEY", "wm_env_init_1111", "wm_test_rot_8888"),
        ("tmdb", "TMDB_ACCESS_TOKEN", "tmdb_env_init_2222", "tmdb_test_rot_7777"),
        ("gemini", "GEMINI_API_KEY", "gem_env_init_3333", "gem_test_rot_6666"),
        ("groq", "GROQ_API_KEY", "groq_env_init_4444", "groq_test_rot_5555"),
    ],
)
def test_individual_provider_lifecycle_validation_encryption_and_no_secret_leak(
    db_app, db_client, monkeypatch, caplog, provider, env_key, initial_val, new_val
):
    db_app.config["INTEGRATION_ENCRYPTION_KEY"] = "test-integration-master-key-2026"
    db_app.config[env_key] = initial_val
    invalidate_integration_cache()
    caplog.set_level(logging.DEBUG)

    csrf = _create_admin_and_login(db_app, db_client)

    # 1. Verify initial env credential tests valid
    ok_resp = MagicMock(status_code=200, text="{}")
    monkeypatch.setattr("app.services.integration_config_service.requests.get", lambda *a, **kw: ok_resp)
    test_init = db_client.post(
        f"/api/admin/integrations/{provider}/test",
        headers={"X-CSRF-Token": csrf},
    )
    assert test_init.status_code == 200
    assert test_init.get_json()["data"]["test"]["valid"] is True

    # 2. Invalid replacement preserves existing credential
    bad_resp = MagicMock(status_code=401, text="Unauthorized")
    monkeypatch.setattr("app.services.integration_config_service.requests.get", lambda *a, **kw: bad_resp)
    bad_res = db_client.post(
        f"/api/admin/integrations/{provider}/validate-update",
        json={"api_key": f"{provider}_invalid_0000"},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_res.status_code == 400
    with db_app.app_context():
        assert get_active_credential(provider) == initial_val

    # 3. Valid replacement activates immediately without restart
    monkeypatch.setattr("app.services.integration_config_service.requests.get", lambda *a, **kw: ok_resp)
    upd_res = db_client.post(
        f"/api/admin/integrations/{provider}/validate-update",
        json={"api_key": new_val},
        headers={"X-CSRF-Token": csrf},
    )
    assert upd_res.status_code == 200
    summary = upd_res.get_json()["data"]["integration"]
    assert summary["source"] == "database_override"
    assert summary["validation_status"] == "valid"
    assert summary["masked_key"] == f"••••{new_val[-4:]}"
    assert summary["can_rollback"] is True
    assert new_val not in upd_res.get_data(as_text=True)

    # 4. Subsequent runtime service calls use the replacement key immediately
    with db_app.app_context():
        assert get_active_credential(provider) == new_val
        if provider == "watchmode":
            assert _get_watchmode_settings()["api_key"] == new_val
        elif provider == "tmdb":
            assert _get_tmdb_settings()["token"] == new_val
        elif provider in {"gemini", "groq"}:
            captured_headers = {}

            def _fake_ai_get(url, headers=None, **kw):
                captured_headers.update(headers or {})
                return MagicMock(status_code=200, raise_for_status=lambda: None)

            monkeypatch.setattr("app.services.ai_provider_service.requests.get", _fake_ai_get)
            hc = ai_provider_service.run_provider_health_check(provider)
            assert hc["status"] == "healthy"
            if provider == "gemini":
                assert captured_headers.get("x-goog-api-key") == new_val
            else:
                assert captured_headers.get("Authorization") == f"Bearer {new_val}"

        # 5. Confirm encrypted in MongoDB & audit log without plaintext
        db = mongo.get_db()
        stored = db[INTEGRATION_CONFIGS_COLLECTION].find_one({"provider": provider})
        assert stored is not None
        assert stored["encrypted_credential"]["alg"] == "AES-256-GCM"
        assert new_val not in str(stored)
        assert initial_val not in str(stored)
        audit = db["admin_audit_logs"].find_one({"action": "integration_key_updated", "target_id": provider})
        assert audit is not None
        assert new_val not in str(audit)

    # 6. Confirm plaintext never appeared in logs
    assert new_val not in caplog.text
    assert initial_val not in caplog.text

    # 7. Rollback restores initial credential
    rb_res = db_client.post(
        f"/api/admin/integrations/{provider}/rollback",
        headers={"X-CSRF-Token": csrf},
    )
    assert rb_res.status_code == 200
    with db_app.app_context():
        assert get_active_credential(provider) == initial_val


@pytest.mark.parametrize(
    ("status_code", "body_text", "expected_status", "expected_http"),
    [
        (401, "Invalid token", "invalid", 400),
        (402, "Quota exceeded", "quota_exhausted", 502),
        (429, "Rate limit reached", "rate_limited", 502),
        (503, "Service unavailable", "provider_outage", 502),
    ],
)
def test_provider_error_classification_and_key_preservation(
    db_app, db_client, monkeypatch, status_code, body_text, expected_status, expected_http
):
    db_app.config["INTEGRATION_ENCRYPTION_KEY"] = "test-integration-master-key-2026"
    db_app.config["WATCHMODE_API_KEY"] = "wm_working_key_1234"
    invalidate_integration_cache()
    csrf = _create_admin_and_login(db_app, db_client)

    err_resp = MagicMock(status_code=status_code, text=body_text)
    monkeypatch.setattr("app.services.integration_config_service.requests.get", lambda *a, **kw: err_resp)

    res = db_client.post(
        "/api/admin/integrations/watchmode/validate-update",
        json={"api_key": "wm_failing_key_9999"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == expected_http
    assert res.get_json()["error"]["details"]["validation_status"] == expected_status
    with db_app.app_context():
        assert get_active_credential("watchmode") == "wm_working_key_1234"


def test_provider_timeout_preserves_existing_key(db_app, db_client, monkeypatch):
    db_app.config["INTEGRATION_ENCRYPTION_KEY"] = "test-integration-master-key-2026"
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb_working_1234"
    invalidate_integration_cache()
    csrf = _create_admin_and_login(db_app, db_client)

    def _timeout(*a, **kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr("app.services.integration_config_service.requests.get", _timeout)
    res = db_client.post(
        "/api/admin/integrations/tmdb/validate-update",
        json={"api_key": "tmdb_timeout_9999"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 502
    assert res.get_json()["error"]["details"]["validation_status"] == "timeout"
    with db_app.app_context():
        assert get_active_credential("tmdb") == "tmdb_working_1234"


def test_concurrent_updates_are_serialized_safely(db_app, monkeypatch):
    db_app.config["INTEGRATION_ENCRYPTION_KEY"] = "test-integration-master-key-2026"
    invalidate_integration_cache()
    monkeypatch.setattr(
        "app.services.integration_config_service.requests.get",
        lambda *a, **kw: MagicMock(status_code=200, text="{}"),
    )

    errors = []

    def _worker(key_val: str):
        try:
            with db_app.app_context():
                validate_and_update_integration(
                    "watchmode",
                    key_val,
                    admin_id="admin1",
                    admin_username="int_admin",
                )
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=_worker, args=("wm_concurrent_A_1111",))
    t2 = threading.Thread(target=_worker, args=("wm_concurrent_B_2222",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert errors == []
    with db_app.app_context():
        active = get_active_credential("watchmode")
        assert active in {"wm_concurrent_A_1111", "wm_concurrent_B_2222"}


def test_integration_override_persists_across_backend_restart(monkeypatch):
    shared_client = mongomock.MongoClient()
    master = "restart-persistence-master-key-2026"

    app1 = create_app(
        config_name="testing",
        config_overrides={
            "SECRET_KEY": "test-secret-key",
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
            "FRONTEND_URL": "http://localhost:5173",
            "TMDB_ACCESS_TOKEN": "tmdb_old_env_token",
            "INTEGRATION_ENCRYPTION_KEY": master,
            "MONGO_CLIENT_CLASS": lambda *a, **kw: shared_client,
        },
        load_env=False,
    )
    invalidate_integration_cache()
    client1 = app1.test_client()
    csrf = _create_admin_and_login(app1, client1)

    ok_resp = MagicMock(status_code=200, text="{}")
    monkeypatch.setattr("app.services.integration_config_service.requests.get", lambda *a, **kw: ok_resp)

    res = client1.post(
        "/api/admin/integrations/tmdb/validate-update",
        json={"api_key": "tmdb_new_persisted_token_7777"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200
    mongo.close()
    invalidate_integration_cache()

    app2 = create_app(
        config_name="testing",
        config_overrides={
            "SECRET_KEY": "test-secret-key",
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
            "FRONTEND_URL": "http://localhost:5173",
            "TMDB_ACCESS_TOKEN": "tmdb_old_env_token",
            "INTEGRATION_ENCRYPTION_KEY": master,
            "MONGO_CLIENT_CLASS": lambda *a, **kw: shared_client,
        },
        load_env=False,
    )
    with app2.app_context():
        assert _get_tmdb_settings()["token"] == "tmdb_new_persisted_token_7777"
    mongo.close()
