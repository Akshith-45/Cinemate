"""Tests for health, configuration readiness, secret redaction, and CORS."""

from __future__ import annotations

from app import create_app


def test_health_endpoint_returns_healthy_status(client):
    response = client.get("/api/health")
    assert response.status_code == 200

    payload = response.get_json()
    assert payload["status"] == "success"
    assert payload["data"]["status"] == "healthy"
    assert payload["data"]["service"] == "RAID API"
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


def test_cors_allows_raid_and_legacy_vercel_origins_with_preflight(monkeypatch):
    from app.services import recommendation_service, tmdb_service

    app = create_app(
        "testing",
        config_overrides={
            "FRONTEND_URL": "https://cinemate-opal-xi.vercel.app",
            "CORS_ALLOWED_ORIGINS": "https://custom-preview.vercel.app, *",
        },
        load_env=False,
    )
    test_client = app.test_client()

    monkeypatch.setattr(
        recommendation_service,
        "get_theatrical_spotlight",
        lambda **_kwargs: {"movies": [{"id": 1, "title": "Test Film"}], "total_results": 1},
    )
    monkeypatch.setattr(
        tmdb_service,
        "get_trending",
        lambda **_kwargs: {"results": [{"id": 2, "title": "Trending Film"}], "total_results": 1},
    )

    for origin in (
        "https://raid-movies.vercel.app",
        "https://cinemate-opal-xi.vercel.app",
        "https://custom-preview.vercel.app",
    ):
        for path in ("/api/catalog/theatrical-spotlight", "/api/movies/trending"):
            preflight = test_client.options(
                path,
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
                },
            )
            assert preflight.status_code in (200, 204)
            assert preflight.headers.get("Access-Control-Allow-Origin") == origin
            assert preflight.headers.get("Access-Control-Allow-Origin") != "*"
            assert preflight.headers.get("Access-Control-Allow-Credentials") == "true"

            resp = test_client.get(path, headers={"Origin": origin})
            assert resp.status_code == 200
            assert resp.headers.get("Access-Control-Allow-Origin") == origin
            assert resp.headers.get("Access-Control-Allow-Credentials") == "true"

    # Wildcard origin must never be echoed or allowed with credentials
    evil_preflight = test_client.options(
        "/api/catalog/theatrical-spotlight",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert evil_preflight.headers.get("Access-Control-Allow-Origin") is None
