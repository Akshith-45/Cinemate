"""Integration tests for public movie and TV endpoints (/api/movies/* and /api/tv/*)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import requests


def _mock_tmdb_http_response(status_code: int = 200, payload: dict | None = None, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = payload if payload is not None else {"ok": True}
    return resp


def _login_user_with_preferences(client, monkeypatch, *, language: str = "fr", country: str = "FR"):
    init_res = client.get("/api/auth/google/init")
    data = init_res.get_json()["data"]
    state, nonce = data["state"], data["nonce"]

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: {
            "sub": "sub-movie-prefs",
            "email": "prefs@example.com",
            "email_verified": True,
            "name": "Movie Fan",
            "picture": "",
            "iss": "https://accounts.google.com",
            "aud": "test-google-client-id.apps.googleusercontent.com",
            "exp": (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
            "nonce": nonce,
        },
    )
    login_res = client.post("/api/auth/google", json={"id_token": "tok", "state": state})
    assert login_res.status_code in (200, 201)
    csrf = login_res.get_json()["data"]["csrf_token"]

    upd = client.put(
        "/api/users/profile",
        json={"preferred_language": language, "preferred_country": country},
        headers={"X-CSRF-Token": csrf},
    )
    assert upd.status_code == 200


def test_all_18_public_movie_and_tv_endpoints_succeed_without_auth(db_app, db_client, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-route-token"

    def fake_get(url, headers=None, params=None, timeout=None, verify=None):
        if url.endswith("/watch/providers"):
            return _mock_tmdb_http_response(200, {"id": 550, "results": {"US": {"link": "https://tmdb.org"}}})
        if "/genre/" in url:
            return _mock_tmdb_http_response(200, {"genres": [{"id": 28, "name": "Action"}]})
        return _mock_tmdb_http_response(200, {"endpoint_hit": url, "params": params})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    endpoints = [
        "/api/movies/search?query=Inception",
        "/api/movies/search/tv?query=Dark",
        "/api/movies/search/multi?query=Nolan",
        "/api/movies/trending?media_type=movie&time_window=week",
        "/api/movies/popular?page=1",
        "/api/movies/upcoming?page=1",
        "/api/movies/now-playing?page=1",
        "/api/movies/discover?sort_by=vote_average.desc&year=2024&genre_ids=28,878&min_vote_average=7.5&min_vote_count=50",
        "/api/movies/genres",
        "/api/movies/genres/tv",
        "/api/movies/550?append_to_response=credits,videos",
        "/api/movies/550/credits",
        "/api/movies/550/videos",
        "/api/movies/550/similar",
        "/api/movies/550/recommendations",
        "/api/movies/550/watch-providers",
        "/api/tv/1399",
        "/api/tv/1399/watch-providers",
    ]

    for url in endpoints:
        res = db_client.get(url)
        assert res.status_code == 200, f"Expected 200 for {url}, got {res.status_code}: {res.get_data(as_text=True)}"
        body = res.get_json()
        assert body["success"] is True
        assert body["status"] == "success"
        assert isinstance(body["data"], dict)
        assert "secret-tmdb-route-token" not in res.get_data(as_text=True)

    # Protected Stage 2 endpoints remain strictly protected
    assert db_client.get("/api/auth/me").status_code == 401
    assert db_client.get("/api/users/profile").status_code == 401


def test_optional_auth_applies_user_language_and_country_preferences(db_app, db_client, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"
    seen_calls = []

    def fake_get(url, headers=None, params=None, timeout=None, verify=None):
        seen_calls.append({"url": url, "params": params})
        if url.endswith("/watch/providers"):
            return _mock_tmdb_http_response(200, {"id": 550, "results": {"FR": {"link": "https://fr.tmdb"}}})
        return _mock_tmdb_http_response(200, {"results": []})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    # Visitor uses defaults (en-US / US)
    assert db_client.get("/api/movies/popular").status_code == 200
    assert seen_calls[-1]["params"]["language"] == "en-US"
    assert seen_calls[-1]["params"]["region"] == "US"

    # Authenticated user uses preferred_language and preferred_country
    _login_user_with_preferences(db_client, monkeypatch, language="fr", country="FR")
    assert db_client.get("/api/movies/popular").status_code == 200
    assert seen_calls[-1]["params"]["language"] == "fr"
    assert seen_calls[-1]["params"]["region"] == "FR"

    wp_res = db_client.get("/api/movies/550/watch-providers")
    assert wp_res.status_code == 200
    assert wp_res.get_json()["data"]["region"] == "FR"

    # Explicit query params override saved preferences
    assert db_client.get("/api/movies/popular?language=es&region=ES").status_code == 200
    assert seen_calls[-1]["params"]["language"] == "es"
    assert seen_calls[-1]["params"]["region"] == "ES"

    # Invalid session cookie still falls back safely to visitor defaults
    db_client.set_cookie("cm_session", "stale-or-invalid-cookie")
    assert db_client.get("/api/movies/upcoming").status_code == 200
    assert seen_calls[-1]["params"]["language"] == "en-US"


def test_movie_route_validation_rejects_bad_params_and_tmdb_ids(db_app, db_client):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"

    # Missing search query
    missing_q = db_client.get("/api/movies/search")
    assert missing_q.status_code == 400
    assert missing_q.get_json()["errors"]["query"]

    # Invalid pagination
    bad_page = db_client.get("/api/movies/popular?page=501")
    assert bad_page.status_code == 400
    assert bad_page.get_json()["errors"]["page"]

    # Invalid sort_by / year / genre_ids
    assert db_client.get("/api/movies/discover?sort_by=invalid.desc").status_code == 400
    assert db_client.get("/api/movies/discover?year=1800").status_code == 400
    assert db_client.get("/api/movies/discover?genre_ids=28,abc").status_code == 400
    assert db_client.get("/api/movies/discover?min_vote_average=notanumber").status_code == 400

    # Unsupported query parameter & NoSQL operator key
    assert db_client.get("/api/movies/popular?arbitrary_url=https://evil.com").status_code == 400
    assert db_client.get("/api/movies/popular?$ne=1").status_code == 400

    # Invalid TMDB IDs on movie and TV detail/subresource endpoints
    for bad_path in (
        "/api/movies/abc",
        "/api/movies/0",
        "/api/movies/-5",
        "/api/movies/not-an-id/credits",
        "/api/tv/abc",
        "/api/tv/0/watch-providers",
    ):
        res = db_client.get(bad_path)
        assert res.status_code == 400, f"Expected 400 for {bad_path}, got {res.status_code}"


def test_movie_route_rate_limiting_and_upstream_errors(db_app, db_client, monkeypatch):
    secret_token = "tmdb-secret-should-never-leak"
    db_app.config["TMDB_ACCESS_TOKEN"] = secret_token
    db_app.config["MOVIES_RATE_LIMIT_MAX"] = 20
    db_app.config["MOVIES_RATE_LIMIT_WINDOW_SECONDS"] = 60

    # 404 NotFound from TMDB
    monkeypatch.setattr(
        "app.services.tmdb_service.requests.get",
        lambda *a, **kw: _mock_tmdb_http_response(404, {"status_message": "Not found"}),
    )
    not_found = db_client.get("/api/movies/99999999")
    assert not_found.status_code == 404
    assert not_found.get_json()["error"]["code"] == "TMDB_NOT_FOUND"

    # 429 from TMDB upstream
    monkeypatch.setattr(
        "app.services.tmdb_service.requests.get",
        lambda *a, **kw: _mock_tmdb_http_response(429, headers={"Retry-After": "12"}),
    )
    upstream_429 = db_client.get("/api/movies/popular")
    assert upstream_429.status_code == 429
    assert upstream_429.headers.get("Retry-After") == "12"

    # 5xx / connection failure does not leak token or raw exception
    def fail_conn(*a, **kw):
        raise requests.exceptions.ConnectionError(f"upstream failed with {secret_token}")

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fail_conn)
    upstream_err = db_client.get("/api/movies/upcoming")
    assert upstream_err.status_code == 503
    assert secret_token not in upstream_err.get_data(as_text=True)

    # Local route rate limiting (3 requests already recorded above)
    db_app.config["MOVIES_RATE_LIMIT_MAX"] = 3
    limited = db_client.get("/api/movies/now-playing")
    assert limited.status_code == 429
    assert limited.get_json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "Retry-After" in limited.headers
