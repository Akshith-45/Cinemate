"""Tests for MongoDB connectivity checks, error handling, and lifecycle management."""

from __future__ import annotations

from unittest.mock import MagicMock

from pymongo.errors import ServerSelectionTimeoutError

from app import create_app
from app.extensions import mongo


def test_database_health_returns_503_when_mongo_uri_missing(client):
    response = client.get("/api/health/database")
    assert response.status_code == 503

    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "MONGO_URI is not configured" in payload["error"]["message"]


def test_database_health_returns_503_for_invalid_mongo_uri_scheme():
    secret_token = "secret-password-should-not-leak"
    app = create_app(
        config_name="testing",
        config_overrides={
            "MONGO_URI": f"http://user:{secret_token}@localhost:27017",
        },
        load_env=False,
    )

    response = app.test_client().get("/api/health/database")
    assert response.status_code == 503
    raw_body = response.get_data(as_text=True)
    assert secret_token not in raw_body
    assert "invalid scheme" in response.get_json()["error"]["message"]
    mongo.close()


def test_database_health_returns_503_on_pymongo_connection_failure():
    app = create_app(
        config_name="testing",
        config_overrides={
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
        },
        load_env=False,
    )

    mock_client = MagicMock()
    mock_client.admin.command.side_effect = ServerSelectionTimeoutError("timed out")
    mongo._client = mock_client

    response = app.test_client().get("/api/health/database")
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert payload["error"]["details"]["database"] == "cinemate_db"
    mongo.close()


def test_database_health_returns_200_when_ping_succeeds():
    app = create_app(
        config_name="testing",
        config_overrides={
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
        },
        load_env=False,
    )

    mock_client = MagicMock()
    mock_client.admin.command.return_value = {"ok": 1.0}
    mongo._client = mock_client

    response = app.test_client().get("/api/health/database")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "success"
    assert payload["data"]["connected"] is True
    assert payload["data"]["database"] == "cinemate_db"
    assert isinstance(payload["data"]["latency_ms"], float)
    mock_client.admin.command.assert_called_once_with("ping")

    mongo.close()
    assert mongo._client is None
