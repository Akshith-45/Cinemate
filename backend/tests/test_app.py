"""Tests for Flask application factory, error handling, and configuration validation."""

from __future__ import annotations

import pytest

from app import create_app
from app.utils.errors import ConfigurationError


def test_app_factory_initializes_with_expected_defaults(app):
    assert app.config["TESTING"] is True
    assert app.config["DATABASE_NAME"] == "cinemate_db"
    assert "health" in app.blueprints


def test_not_found_returns_standard_json_error(client):
    response = client.get("/api/nonexistent-endpoint")
    assert response.status_code == 404

    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["error"]["code"] == "NOT_FOUND"
    assert "X-Request-ID" in response.headers


def test_unhandled_exception_does_not_leak_internal_details():
    app = create_app(
        config_name="testing",
        config_overrides={"PROPAGATE_EXCEPTIONS": False},
        load_env=False,
    )

    @app.get("/api/test-crash")
    def trigger_crash():
        raise RuntimeError("sensitive internal detail should not leak")

    test_client = app.test_client()
    response = test_client.get("/api/test-crash")

    assert response.status_code == 500
    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "sensitive internal detail" not in response.get_data(as_text=True)


def test_production_config_requires_core_environment_variables(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("MONGO_URI", raising=False)

    with pytest.raises(ConfigurationError) as exc_info:
        create_app(
            config_name="production",
            config_overrides={"SECRET_KEY": "", "MONGO_URI": ""},
            load_env=False,
        )

    assert "missing_variables" in exc_info.value.details
    assert "SECRET_KEY" in exc_info.value.details["missing_variables"]
    assert "MONGO_URI" in exc_info.value.details["missing_variables"]


def test_tmdb_configuration_defaults_and_env_overrides(monkeypatch):
    from app.config import CORE_REQUIRED_VARS, FUTURE_INTEGRATION_VARS, BaseConfig

    assert "TMDB_ACCESS_TOKEN" not in CORE_REQUIRED_VARS
    assert "TMDB_ACCESS_TOKEN" in FUTURE_INTEGRATION_VARS

    monkeypatch.setenv("TMDB_BASE_URL", "https://custom.tmdb.test/3/")
    monkeypatch.setenv("TMDB_IMAGE_BASE_URL", "https://images.tmdb.test/t/p/")
    monkeypatch.setenv("TMDB_REQUEST_TIMEOUT", "15.5")
    monkeypatch.setenv("TMDB_CACHE_TTL", "7200")
    monkeypatch.setenv("TMDB_ACCESS_TOKEN", "secret-tmdb-token-do-not-expose")

    refreshed = BaseConfig.refresh_from_env()
    assert refreshed["TMDB_BASE_URL"] == "https://custom.tmdb.test/3"
    assert refreshed["TMDB_IMAGE_BASE_URL"] == "https://images.tmdb.test/t/p"
    assert refreshed["TMDB_REQUEST_TIMEOUT"] == 15.5
    assert refreshed["TMDB_CACHE_TTL"] == 7200

    app = create_app(config_name="development", load_env=False)
    assert app.config["TMDB_BASE_URL"] == "https://custom.tmdb.test/3"
    assert app.config["TMDB_CACHE_TTL"] == 7200

    # Ensure /api/health/config never exposes TMDB_ACCESS_TOKEN
    resp = app.test_client().get("/api/health/config")
    assert resp.status_code == 200
    assert "secret-tmdb-token-do-not-expose" not in resp.get_data(as_text=True)
    assert resp.get_json()["data"]["integrations"]["TMDB_ACCESS_TOKEN"]["configured"] is True
