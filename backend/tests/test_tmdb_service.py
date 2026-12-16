"""Unit and integration tests for the TMDB client and cache-aside service layer."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
import requests

from app.extensions import mongo
from app.models import MOVIE_CACHE_COLLECTION
from app.services import tmdb_service
from app.utils.errors import (
    AppError,
    ConfigurationError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)


def _mock_response(status_code: int = 200, json_data=None, headers=None, json_error: Exception | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    if json_error is not None:
        resp.json.side_effect = json_error
    else:
        resp.json.return_value = json_data if json_data is not None else {}
    return resp


def test_tmdb_bearer_auth_and_cache_aside_hit_and_miss(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-bearer-token"
    db_app.config["TMDB_BASE_URL"] = "https://api.themoviedb.org/3"
    db_app.config["TMDB_REQUEST_TIMEOUT"] = 8.0
    db_app.config["TMDB_CACHE_TTL"] = 1200

    calls = []

    def fake_get(url, headers=None, params=None, timeout=None, verify=None):
        calls.append({"url": url, "headers": headers, "params": params, "timeout": timeout, "verify": verify})
        return _mock_response(
            200,
            {"page": 1, "results": [{"id": 438631, "title": "Dune"}]},
        )

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        # Cache miss -> calls TMDB with Bearer header & verify=True
        first = tmdb_service.search_movies("  Dune  ", page="1", language="en-US", region="us")
        assert first["results"][0]["title"] == "Dune"
        assert len(calls) == 1
        assert calls[0]["url"] == "https://api.themoviedb.org/3/search/movie"
        assert calls[0]["headers"]["Authorization"] == "Bearer tmdb-secret-bearer-token"
        assert calls[0]["verify"] is True
        assert calls[0]["timeout"] == 8.0
        assert calls[0]["params"]["region"] == "US"

        # Cache hit -> does NOT call TMDB again
        second = tmdb_service.search_movies("Dune", page=1, language="en-US", region="US")
        assert second == first
        assert len(calls) == 1

        # Verify cache entry has no token stored
        db = mongo.get_db()
        doc = db[MOVIE_CACHE_COLLECTION].find_one()
        assert doc is not None
        assert "tmdb-secret-bearer-token" not in str(doc)


def test_tmdb_expired_cache_treated_as_miss(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    call_count = 0

    def fake_get(url, **kwargs):
        nonlocal call_count
        call_count += 1
        return _mock_response(200, {"id": 550, "call": call_count})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        first = tmdb_service.get_movie_details(550)
        assert first["call"] == 1

        # Advance logical clock past TTL so cached item is expired
        future = datetime.now(timezone.utc) + timedelta(seconds=7200)
        monkeypatch.setattr("app.models.movie_cache_model.utc_now", lambda: future)

        second = tmdb_service.get_movie_details(550)
        assert second["call"] == 2
        assert call_count == 2


def test_tmdb_deterministic_cache_keys_and_param_normalization():
    p1 = tmdb_service.normalize_query_params(
        {"query": "  Inception ", "page": 1, "language": "en-US", "region": None, "include_adult": False}
    )
    p2 = tmdb_service.normalize_query_params(
        {"include_adult": False, "region": "   ", "language": "en-US", "page": 1, "query": "Inception"}
    )
    assert p1 == p2
    assert tmdb_service.build_cache_key("/search/movie", p1) == tmdb_service.build_cache_key(
        "/search/movie", p2
    )
    assert "language=en-US" in tmdb_service.build_cache_key("/search/movie", p1)

    for bad_endpoint in ("https://evil.example.com/movie", "//evil.example.com/x", "/movie/../secret"):
        with pytest.raises(ValidationError):
            tmdb_service._validate_endpoint_path(bad_endpoint)


def test_tmdb_all_service_methods_success(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    seen_urls = []

    def fake_get(url, headers=None, params=None, timeout=None, verify=None):
        seen_urls.append((url, params))
        if url.endswith("/watch/providers"):
            return _mock_response(200, {"id": 550, "results": {"US": {"link": "https://tmdb.org"}}})
        if url.endswith("/genre/movie/list") or url.endswith("/genre/tv/list"):
            return _mock_response(200, {"genres": [{"id": 28, "name": "Action"}]})
        return _mock_response(200, {"ok": True, "url": url})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        assert tmdb_service.search_movies("Matrix")["ok"] is True
        assert tmdb_service.search_tv("Dark", first_air_date_year=2017)["ok"] is True
        assert tmdb_service.search_multi("Nolan")["ok"] is True
        assert tmdb_service.get_trending("movie", "week")["ok"] is True
        assert tmdb_service.get_popular_movies(region="US")["ok"] is True
        assert tmdb_service.get_upcoming_movies(region="US")["ok"] is True
        assert tmdb_service.get_now_playing_movies(region="US")["ok"] is True
        assert tmdb_service.discover_movies(
            sort_by="vote_average.desc",
            year=2024,
            genre_ids=[28, 878],
            min_vote_average=7.0,
            min_vote_count=100,
        )["ok"] is True
        assert tmdb_service.get_movie_details(550, append_to_response=["credits", "videos"])["ok"] is True
        assert tmdb_service.get_tv_details(1399, append_to_response="content_ratings")["ok"] is True
        assert tmdb_service.get_movie_credits(550)["ok"] is True
        assert tmdb_service.get_movie_videos(550)["ok"] is True
        assert tmdb_service.get_similar_movies(550)["ok"] is True
        assert tmdb_service.get_movie_recommendations(550)["ok"] is True
        assert tmdb_service.get_movie_watch_providers(550, region="US")["results"]["link"]
        assert tmdb_service.get_tv_watch_providers(1399, region="US")["results"]["link"]
        assert tmdb_service.get_movie_genres()["genres"][0]["id"] == 28
        assert tmdb_service.get_tv_genres()["genres"][0]["id"] == 28

    assert len(seen_urls) == 18


def test_tmdb_error_handling_and_token_redaction(db_app, monkeypatch, caplog):
    secret_token = "super-secret-tmdb-token-999"
    db_app.config["TMDB_ACCESS_TOKEN"] = secret_token
    caplog.set_level(logging.DEBUG)

    with db_app.app_context():
        db = mongo.get_db()

        # 401 unauthorized from TMDB (never caches, never exposes token)
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(401, {"status_message": f"bad {secret_token}"}),
        )
        with pytest.raises(AppError) as exc_401:
            tmdb_service.get_popular_movies()
        assert exc_401.value.status_code == 502
        assert secret_token not in exc_401.value.message
        assert db[MOVIE_CACHE_COLLECTION].count_documents({}) == 0

        # 404 NotFoundError
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(404, {"status_message": "Not found"}),
        )
        with pytest.raises(NotFoundError):
            tmdb_service.get_movie_details(99999999)

        # 429 RateLimitError
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(429, headers={"Retry-After": "15"}),
        )
        with pytest.raises(RateLimitError) as exc_429:
            tmdb_service.get_popular_movies()
        assert exc_429.value.status_code == 429
        assert exc_429.value.retry_after == 15

        # 500 upstream error
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(503, {"error": "internal"}),
        )
        with pytest.raises(AppError) as exc_5xx:
            tmdb_service.get_popular_movies()
        assert exc_5xx.value.status_code == 502

        # Malformed / non-JSON response
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(200, json_error=ValueError("invalid json")),
        )
        with pytest.raises(AppError) as exc_json:
            tmdb_service.get_popular_movies()
        assert exc_json.value.code == "TMDB_MALFORMED_RESPONSE"

        # Timeout
        def raise_timeout(*a, **kw):
            raise requests.exceptions.Timeout(f"timeout with {secret_token}")

        monkeypatch.setattr("app.services.tmdb_service.requests.get", raise_timeout)
        with pytest.raises(AppError) as exc_to:
            tmdb_service.get_popular_movies()
        assert exc_to.value.status_code == 504
        assert secret_token not in exc_to.value.message

        # Connection failure
        def raise_conn(*a, **kw):
            raise requests.exceptions.ConnectionError(f"conn fail {secret_token}")

        monkeypatch.setattr("app.services.tmdb_service.requests.get", raise_conn)
        with pytest.raises(AppError) as exc_conn:
            tmdb_service.get_popular_movies()
        assert exc_conn.value.status_code == 503
        assert secret_token not in exc_conn.value.message

        # Failed responses must never be cached
        assert db[MOVIE_CACHE_COLLECTION].count_documents({}) == 0

        # Token must never appear in any logs
        assert secret_token not in caplog.text


def test_tmdb_missing_token_raises_configuration_error(db_app):
    db_app.config["TMDB_ACCESS_TOKEN"] = ""
    with db_app.app_context():
        with pytest.raises(ConfigurationError):
            tmdb_service.get_popular_movies()
