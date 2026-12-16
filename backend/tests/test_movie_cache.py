"""Tests for MongoDB movie_cache collection model, indexes, TTL, and error handling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models import (
    MOVIE_CACHE_COLLECTION,
    delete_cache_entry,
    ensure_movie_cache_indexes,
    get_cached_response,
    upsert_cache_entry,
)
from app.utils.errors import DatabaseConnectionError, ValidationError


def test_movie_cache_insert_and_retrieve(db_app):
    with db_app.app_context():
        created = upsert_cache_entry(
            cache_key="tmdb:/movie/550:lang=en-US",
            endpoint="/movie/550",
            query_params={"language": "en-US"},
            response_data={"id": 550, "title": "Fight Club"},
            ttl_seconds=1800,
        )

        assert created["cache_key"] == "tmdb:/movie/550:lang=en-US"
        assert created["endpoint"] == "/movie/550"
        assert created["query_params"] == {"language": "en-US"}
        assert created["response_data"]["title"] == "Fight Club"
        assert created["expires_at"] > created["created_at"]

        fetched = get_cached_response("tmdb:/movie/550:lang=en-US")
        assert fetched is not None
        assert fetched["response_data"] == {"id": 550, "title": "Fight Club"}

        assert get_cached_response("tmdb:/movie/999999:missing") is None


def test_movie_cache_update_existing_entry(db_app):
    with db_app.app_context():
        first = upsert_cache_entry(
            cache_key="tmdb:/trending/movie/day:page=1",
            endpoint="/trending/movie/day",
            query_params={"page": 1},
            response_data={"page": 1, "results": [{"id": 1}]},
            ttl_seconds=600,
        )

        updated = upsert_cache_entry(
            cache_key="tmdb:/trending/movie/day:page=1",
            endpoint="/trending/movie/day",
            query_params={"page": 1, "language": "en-US"},
            response_data={"page": 1, "results": [{"id": 1}, {"id": 2}]},
            ttl_seconds=3600,
        )

        db = mongo.get_db()
        assert db[MOVIE_CACHE_COLLECTION].count_documents({"cache_key": "tmdb:/trending/movie/day:page=1"}) == 1
        assert updated["response_data"]["results"] == [{"id": 1}, {"id": 2}]
        assert updated["query_params"] == {"page": 1, "language": "en-US"}
        assert updated["created_at"] == first["created_at"]
        assert updated["expires_at"] >= first["expires_at"]


def test_movie_cache_delete_entry(db_app):
    with db_app.app_context():
        upsert_cache_entry(
            cache_key="tmdb:/genre/movie/list",
            endpoint="/genre/movie/list",
            response_data={"genres": [{"id": 28, "name": "Action"}]},
        )

        assert delete_cache_entry("tmdb:/genre/movie/list") is True
        assert delete_cache_entry("tmdb:/genre/movie/list") is False
        assert get_cached_response("tmdb:/genre/movie/list") is None


def test_movie_cache_unique_and_ttl_indexes_idempotent(db_app):
    with db_app.app_context():
        db = mongo.get_db()
        ensure_movie_cache_indexes(db)
        ensure_movie_cache_indexes(db)

        indexes = db[MOVIE_CACHE_COLLECTION].index_information()
        assert "uq_movie_cache_key" in indexes
        assert indexes["uq_movie_cache_key"]["unique"] is True
        assert list(indexes["uq_movie_cache_key"]["key"]) == [("cache_key", 1)]

        assert "ttl_movie_cache_expires_at" in indexes
        assert indexes["ttl_movie_cache_expires_at"]["expireAfterSeconds"] == 0
        assert list(indexes["ttl_movie_cache_expires_at"]["key"]) == [("expires_at", 1)]

        now = datetime.now(timezone.utc)
        db[MOVIE_CACHE_COLLECTION].insert_one(
            {
                "cache_key": "duplicate-key-test",
                "endpoint": "/movie/1",
                "query_params": {},
                "response_data": {"id": 1},
                "created_at": now,
                "expires_at": now + timedelta(minutes=10),
            }
        )
        with pytest.raises(DuplicateKeyError):
            db[MOVIE_CACHE_COLLECTION].insert_one(
                {
                    "cache_key": "duplicate-key-test",
                    "endpoint": "/movie/1",
                    "query_params": {},
                    "response_data": {"id": 1},
                    "created_at": now,
                    "expires_at": now + timedelta(minutes=10),
                }
            )


def test_movie_cache_expired_entry_returns_none_and_cleans_up(db_app, monkeypatch):
    with db_app.app_context():
        upsert_cache_entry(
            cache_key="tmdb:/movie/expired",
            endpoint="/movie/expired",
            response_data={"id": 42},
            ttl_seconds=60,
        )

        # Advance logical clock past expires_at to test application-level expiry guard
        future_now = datetime.now(timezone.utc) + timedelta(seconds=120)
        monkeypatch.setattr("app.models.movie_cache_model.utc_now", lambda: future_now)

        assert get_cached_response("tmdb:/movie/expired") is None
        db = mongo.get_db()
        assert db[MOVIE_CACHE_COLLECTION].count_documents({"cache_key": "tmdb:/movie/expired"}) == 0


def test_movie_cache_never_stores_tokens_or_secrets(db_app):
    with db_app.app_context():
        entry = upsert_cache_entry(
            cache_key="tmdb:/search/movie:q=dune",
            endpoint="/search/movie",
            query_params={
                "query": "dune",
                "api_key": "secret-api-key",
                "TMDB_ACCESS_TOKEN": "secret-bearer",
                "Authorization": "Bearer secret",
            },
            response_data={"results": []},
        )
        assert entry["query_params"] == {"query": "dune"}


def test_movie_cache_mongodb_failure_handling_and_validation():
    failing_collection = MagicMock()
    failing_collection.create_indexes.side_effect = PyMongoError("index error")
    failing_collection.find_one.side_effect = PyMongoError("read timeout")
    failing_collection.find_one_and_update.side_effect = PyMongoError("write error")
    failing_collection.delete_one.side_effect = PyMongoError("delete error")

    failing_db = MagicMock()
    failing_db.__getitem__.return_value = failing_collection

    with pytest.raises(DatabaseConnectionError):
        ensure_movie_cache_indexes(failing_db)

    with pytest.raises(DatabaseConnectionError):
        get_cached_response("tmdb:/movie/1", db=failing_db)

    with pytest.raises(DatabaseConnectionError):
        delete_cache_entry("tmdb:/movie/1", db=failing_db)

    # Allow index creation to succeed, then fail on find_one_and_update
    failing_collection.create_indexes.side_effect = None
    with pytest.raises(DatabaseConnectionError):
        upsert_cache_entry(
            cache_key="tmdb:/movie/1",
            endpoint="/movie/1",
            response_data={"id": 1},
            db=failing_db,
        )

    with pytest.raises(ValidationError):
        get_cached_response("   ", db=failing_db)
