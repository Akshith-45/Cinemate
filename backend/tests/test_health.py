"""Tests for health, configuration readiness, secret redaction, and CORS."""

from __future__ import annotations

from app import create_app


def test_health_endpoint_returns_healthy_status(client):
    response = client.get("/api/health")
    assert response.status_code == 200

    payload = response.get_json()
    assert payload["status"] == "success"
    assert payload["data"]["status"] == "healthy"
    assert payload["data"]["service"] == "CineMate API"
    assert payload["meta"]["request_id"]


def test_config_endpoint_reports_missing_required_vars(client):
    response = client.get("/api/health/config")
    assert response.status_code == 200

    payload = response.get_json()
    data = payload["data"]
    assert data["status"] == "incomplete"
    assert data["database_name"] == "cinemate_db"
    assert "MONGO_URI" in data["missing_required"]
    assert data["core"]["MONGO_URI"]["configured"] is False
    assert data["core"]["SECRET_KEY"]["configured"] is True


def test_config_endpoint_never_exposes_secret_values():
    secret_sentinel = "super-secret-value-do-not-leak"
    app = create_app(
        config_name="testing",
        config_overrides={
            "SECRET_KEY": f"{secret_sentinel}-flask",
            "MONGO_URI": f"mongodb+srv://user:{secret_sentinel}@cluster.mongodb.net/",
            "GEMINI_API_KEY": f"{secret_sentinel}-gemini",
            "TMDB_ACCESS_TOKEN": f"{secret_sentinel}-tmdb",
            "GOOGLE_CLIENT_ID": f"{secret_sentinel}-google-id",
            "GOOGLE_CLIENT_SECRET": f"{secret_sentinel}-google-secret",
            "CLOUDINARY_CLOUD_NAME": f"{secret_sentinel}-cloud",
            "CLOUDINARY_API_KEY": f"{secret_sentinel}-cloud-key",
            "CLOUDINARY_API_SECRET": f"{secret_sentinel}-cloud-secret",
        },
        load_env=False,
    )

    response = app.test_client().get("/api/health/config")
    assert response.status_code == 200

    raw_body = response.get_data(as_text=True)
    assert secret_sentinel not in raw_body

    data = response.get_json()["data"]
    assert data["status"] == "ready"
    assert data["missing_required"] == []
    assert data["missing_optional"] == []


def test_cors_allows_configured_frontend_origin_and_blocks_unknown_origin(client):
    allowed_resp = client.get(
        "/api/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert allowed_resp.status_code == 200
    assert allowed_resp.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"

    blocked_resp = client.get(
        "/api/health",
        headers={"Origin": "https://untrusted.example.com"},
    )
    assert blocked_resp.status_code == 200
    assert blocked_resp.headers.get("Access-Control-Allow-Origin") is None
