"""Tests for Phase A Step A2: activity, review, watch provider services & TMDB optimisations."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
import requests
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    MOVIE_CACHE_COLLECTION,
    REVIEWS_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    list_activity_events,
    upsert_cache_entry,
)
from app.services import activity_service, review_service, tmdb_service, watch_provider_service
from app.utils.errors import (
    AppError,
    AuthorizationError,
    ConflictError,
    DatabaseConnectionError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)


def _mock_response(
    status_code: int = 200,
    json_data: dict | None = None,
    headers: dict | None = None,
):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


# ---------------------------------------------------------------------------
# PART 1: Activity service transitions, idempotency, snapshots & independence
# ---------------------------------------------------------------------------


def test_activity_watched_idempotency_rewatch_and_timestamp_preservation(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    tmdb_calls = []

    def fake_get(url, **kwargs):
        tmdb_calls.append(url)
        return _mock_response(
            200,
            {
                "id": 550,
                "title": "Fight Club",
                "release_date": "1999-10-15",
                "poster_path": "/fc.jpg",
                "genres": [{"id": 18, "name": "Drama"}],
            },
        )

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        uid = ObjectId()

        # First mark_watched: fetches TMDB once, sets watch_count=1, records 1 watched event
        first = activity_service.mark_watched(uid, 550, "movie")
        assert first["watched"] is True
        assert first["watch_count"] == 1
        assert first["first_watched_at"] is not None
        assert first["last_watched_at"] == first["first_watched_at"]
        assert first["movie_snapshot"]["title"] == "Fight Club"
        assert first["movie_snapshot"]["release_year"] == 1999
        assert first["movie_snapshot"]["genre_ids"] == [18]
        assert len(tmdb_calls) == 1

        # Repeated mark_watched is idempotent (no rewatch increment, no extra event, no TMDB call)
        second = activity_service.mark_watched(uid, 550, "movie")
        assert second["watch_count"] == 1
        assert second["first_watched_at"] == first["first_watched_at"]
        assert len(tmdb_calls) == 1
        assert len(list_activity_events(uid, event_type="watched")) == 1

        # Independent rating & like do NOT call TMDB again because snapshot is reused
        rated = activity_service.rate_media(uid, 550, "movie", 9.0)
        liked = activity_service.like_media(uid, 550, "movie")
        assert rated["rating"] == 9.0
        assert liked["liked"] is True
        assert len(tmdb_calls) == 1

        # remove_watched keeps historical timestamps & count AND leaves rating/like untouched
        unwatched = activity_service.remove_watched(uid, 550, "movie")
        assert unwatched["watched"] is False
        assert unwatched["watch_count"] == 1
        assert unwatched["first_watched_at"] == first["first_watched_at"]
        assert unwatched["last_watched_at"] == first["last_watched_at"]
        assert unwatched["liked"] is True
        assert unwatched["rating"] == 9.0

        # Idempotent remove_watched when already False
        again_unwatched = activity_service.remove_watched(uid, 550, "movie")
        assert again_unwatched["watched"] is False

        # Re-marking watched after remove_watched does NOT inflate watch_count past 1
        rewatched_flag = activity_service.mark_watched(uid, 550, "movie")
        assert rewatched_flag["watched"] is True
        assert rewatched_flag["watch_count"] == 1
        assert rewatched_flag["first_watched_at"] == first["first_watched_at"]

        # Only rewatch_media increments watch_count
        rewatch = activity_service.rewatch_media(uid, 550, "movie")
        assert rewatch["watched"] is True
        assert rewatch["watch_count"] == 2
        assert rewatch["first_watched_at"] == first["first_watched_at"]
        assert rewatch["last_watched_at"] >= first["last_watched_at"]
        rewatch_events = list_activity_events(uid, event_type="rewatched")
        assert len(rewatch_events) == 1
        assert rewatch_events[0]["value"] == {"watch_count": 2}
        assert len(tmdb_calls) == 1


def test_activity_watchlist_likes_ratings_duplicate_prevention_and_tv_separation(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    tmdb_calls = []

    def fake_get(url, **kwargs):
        tmdb_calls.append(url)
        if "/tv/" in url:
            return _mock_response(
                200,
                {
                    "id": 550,
                    "name": "Example Series",
                    "first_air_date": "2022-05-01",
                    "genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}],
                },
            )
        return _mock_response(200, {"id": 550, "title": "Example Movie", "release_date": "2020-01-01"})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        uid = ObjectId()

        # Pre-seed movie cache to confirm cached TMDB response requires 0 HTTP calls
        upsert_cache_entry(
            cache_key=tmdb_service.build_cache_key("/movie/550", {"language": "en-US"}),
            endpoint="/movie/550",
            query_params={"language": "en-US"},
            response_data={"id": 550, "title": "Cached Movie", "release_date": "1999-10-15"},
        )

        added = activity_service.add_to_watchlist(uid, 550, "movie")
        assert added["in_watchlist"] is True
        assert added["movie_snapshot"]["title"] == "Cached Movie"
        assert len(tmdb_calls) == 0  # Used cached TMDB entry!

        # Duplicate watchlist add, like, rating do not produce duplicate events
        activity_service.add_to_watchlist(uid, 550, "movie")
        assert len(list_activity_events(uid, event_type="watchlist_added")) == 1

        activity_service.like_media(uid, 550, "movie")
        activity_service.like_media(uid, 550, "movie")
        assert len(list_activity_events(uid, event_type="liked")) == 1

        activity_service.unlike_media(uid, 550, "movie")
        activity_service.unlike_media(uid, 550, "movie")
        assert len(list_activity_events(uid, event_type="unliked")) == 1

        activity_service.rate_media(uid, 550, "movie", 8.5)
        activity_service.rate_media(uid, 550, "movie", 8.5)
        assert len(list_activity_events(uid, event_type="rated")) == 1

        # Changing rating records a new event with the updated rating
        activity_service.rate_media(uid, 550, "movie", 9.5)
        assert len(list_activity_events(uid, event_type="rated")) == 2

        cleared = activity_service.remove_rating(uid, 550, "movie")
        assert cleared["rating"] is None
        assert cleared["rated_at"] is None
        assert cleared["in_watchlist"] is True  # independent

        removed_wl = activity_service.remove_from_watchlist(uid, 550, "movie")
        assert removed_wl["in_watchlist"] is False
        activity_service.remove_from_watchlist(uid, 550, "movie")
        assert len(list_activity_events(uid, event_type="watchlist_removed")) == 1

        # Same TMDB ID as TV stays completely separate
        tv_state = activity_service.add_to_watchlist(uid, 550, "tv")
        assert tv_state["media_type"] == "tv"
        assert tv_state["movie_snapshot"]["title"] == "Example Series"
        assert activity_service.get_media_activity(uid, 550, "movie")["in_watchlist"] is False

        # Empty activity read does not create a DB record
        unseen = activity_service.get_media_activity(uid, 99999, "movie")
        assert unseen["watched"] is False and unseen["id"] is None
        assert (
            mongo.get_db()[USER_MOVIE_STATES_COLLECTION].count_documents(
                {"user_id": uid, "tmdb_id": 99999}
            )
            == 0
        )

        # Invalid rating & invalid filters
        with pytest.raises(ValidationError):
            activity_service.rate_media(uid, 550, "movie", 4.2)
        with pytest.raises(ValidationError):
            activity_service.rate_media(uid, 550, "movie", None)
        with pytest.raises(ValidationError):
            activity_service.get_watch_history(uid, {"$ne": 1})

        # Watch history & watchlist filtering
        activity_service.mark_watched(uid, 550, "movie")
        history_movies = activity_service.get_watch_history(uid, {"media_type": "movie", "page": 1, "limit": 10})
        watchlist_tv = activity_service.get_watchlist(uid, {"media_type": "tv"})
        assert history_movies["count"] == 1
        assert watchlist_tv["count"] == 1


def test_activity_tmdb_failure_does_not_corrupt_or_block_activity(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    monkeypatch.setattr(
        "app.services.tmdb_service.requests.get",
        lambda *a, **kw: _mock_response(503, {"error": "down"}),
    )

    with db_app.app_context():
        uid = ObjectId()
        state = activity_service.mark_watched(uid, 12345, "movie")
        assert state["watched"] is True
        assert state["watch_count"] == 1
        assert state["movie_snapshot"] == {}
        assert len(list_activity_events(uid, event_type="watched")) == 1


def test_activity_compensating_rollback_on_event_failure(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = ""
    with db_app.app_context():
        uid = ObjectId()
        monkeypatch.setattr(
            "app.services.activity_service.record_activity_event",
            MagicMock(side_effect=DatabaseConnectionError("event write failed")),
        )
        with pytest.raises(DatabaseConnectionError):
            activity_service.mark_watched(uid, 777, "movie")

        # State must be rolled back cleanly
        assert (
            mongo.get_db()[USER_MOVIE_STATES_COLLECTION].count_documents(
                {"user_id": uid, "tmdb_id": 777}
            )
            == 0
        )


# ---------------------------------------------------------------------------
# PART 2: Review service ownership, sanitization, replacement & independence
# ---------------------------------------------------------------------------


def test_review_service_ownership_sanitization_replacement_and_watched_independence(db_app):
    with db_app.app_context():
        owner_id = ObjectId()
        other_user_id = ObjectId()

        created = review_service.create_review(
            owner_id,
            27205,
            "movie",
            {
                "title": "  <b>Dream</b> Layers  ",
                "body": "<b>Incredibly</b> crafted <img src=x onerror=alert(1)>heist film.",
                "contains_spoilers": True,
            },
        )
        assert created["title"] == "Dream Layers"
        assert created["body"] == "Incredibly crafted heist film."
        assert created["contains_spoilers"] is True
        assert created["likes_count"] == 0

        # Creating a review must NEVER auto-mark the media as watched
        assert activity_service.get_media_activity(owner_id, 27205, "movie")["watched"] is False
        assert len(list_activity_events(owner_id, event_type="reviewed")) == 1

        # One active review per user/media item
        with pytest.raises(ConflictError):
            review_service.create_review(owner_id, 27205, "movie", {"body": "Duplicate."})

        # Same tmdb_id as TV allowed separately
        tv_review = review_service.create_review(owner_id, 27205, "tv", {"body": "TV review"})
        assert tv_review["media_type"] == "tv"

        # Ownership enforcement
        with pytest.raises(AuthorizationError):
            review_service.update_review(other_user_id, created["id"], {"body": "Hijack"})
        with pytest.raises(AuthorizationError):
            review_service.delete_review(other_user_id, created["id"])

        # Users cannot modify likes_count or inject NoSQL operators
        with pytest.raises(ValidationError):
            review_service.create_review(owner_id, 99, "movie", {"body": "Ok", "likes_count": 500})
        with pytest.raises(ValidationError):
            review_service.update_review(owner_id, created["id"], {"likes_count": 99})
        with pytest.raises(ValidationError):
            review_service.update_review(owner_id, created["id"], {"$set": {"body": "bad"}})

        # Owner can update & read
        updated = review_service.update_review(
            owner_id,
            created["id"],
            {"title": "Updated Title", "contains_spoilers": False},
        )
        assert updated["title"] == "Updated Title"
        assert updated["contains_spoilers"] is False
        assert review_service.get_review(other_user_id, created["id"])["id"] == created["id"]

        # Soft delete + replacement
        deleted = review_service.delete_review(owner_id, created["id"])
        assert deleted["status"] == "removed"
        with pytest.raises(NotFoundError):
            review_service.get_review(owner_id, created["id"])

        replacement = review_service.create_review(
            owner_id,
            27205,
            "movie",
            {"body": "Fresh take after revisiting."},
        )
        assert replacement["id"] != created["id"]

        listing = review_service.list_media_reviews(27205, "movie", {"page": 1, "limit": 10})
        assert listing["count"] == 1
        assert listing["items"][0]["id"] == replacement["id"]


def test_review_service_mongodb_error_handling(db_app, monkeypatch):
    with db_app.app_context():
        uid = ObjectId()
        monkeypatch.setattr(
            "app.services.review_service.record_activity_event",
            MagicMock(side_effect=DatabaseConnectionError("events unavailable")),
        )
        with pytest.raises(DatabaseConnectionError):
            review_service.create_review(uid, 550, "movie", {"body": "Will roll back"})

        assert mongo.get_db()[REVIEWS_COLLECTION].count_documents({"status": "active"}) == 0


# ---------------------------------------------------------------------------
# PART 3: Watch provider categorization, country filtering & URL validation
# ---------------------------------------------------------------------------


def test_watch_provider_service_categories_countries_and_empty_state(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    http_calls = []

    def fake_get(url, **kwargs):
        http_calls.append(url)
        if "/tv/" in url:
            return _mock_response(200, {"id": 1399, "results": {}})
        return _mock_response(
            200,
            {
                "id": 550,
                "results": {
                    "US": {
                        "link": "https://www.themoviedb.org/movie/550/watch?locale=US",
                        "flatrate": [{"provider_id": 8, "provider_name": "Netflix", "logo_path": "/nflx.jpg"}],
                        "free": [{"provider_id": 73, "provider_name": "Tubi TV", "logo_path": "/tubi.jpg"}],
                        "ads": [{"provider_id": 300, "provider_name": "Pluto TV", "logo_path": "/pluto.jpg"}],
                        "rent": [{"provider_id": 2, "provider_name": "Apple TV", "logo_path": "/apple.jpg"}],
                        "buy": [{"provider_id": 3, "provider_name": "Google Play", "logo_path": "/gplay.jpg"}],
                    },
                    "IN": {
                        "link": "javascript:alert(1)",
                        "flatrate": [{"provider_id": 122, "provider_name": "Hotstar", "logo_path": "/hs.jpg"}],
                    },
                },
            },
        )

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        us_providers = watch_provider_service.get_movie_watch_providers(550, country="us")
        assert us_providers["country"] == "US"
        assert us_providers["available"] is True
        assert us_providers["total_count"] == 5
        assert us_providers["tmdb_link"] is None
        assert us_providers["providers"]["subscription"][0]["provider_name"] == "Netflix"
        assert us_providers["providers"]["free"][0]["category"] == "free"
        assert us_providers["providers"]["free_with_ads"][0]["category"] == "free_with_ads"
        assert us_providers["providers"]["rent"][0]["category"] == "rent"
        assert us_providers["providers"]["buy"][0]["category"] == "buy"
        # TMDB fallback preserves availability & logos with destination_url=None
        assert us_providers["providers"]["subscription"][0]["destination_url"] is None
        assert us_providers["providers"]["subscription"][0]["direct_link_available"] is False

        # Second country reuses the cached multi-region TMDB response (0 new HTTP calls!)
        in_providers = watch_provider_service.get_movie_watch_providers(550, country="IN")
        assert in_providers["country"] == "IN"
        assert in_providers["available"] is True
        assert in_providers["tmdb_link"] is None
        assert in_providers["providers"]["subscription"][0]["destination_url"] is None
        assert len(http_calls) == 1

        # Default country resolves cleanly to India (IN)
        default_providers = watch_provider_service.get_movie_watch_providers(550)
        assert default_providers["country"] == "IN"

        # Unavailable country returns clean empty state
        de_providers = watch_provider_service.get_movie_watch_providers(550, country="DE")
        assert de_providers["available"] is False
        assert de_providers["total_count"] == 0
        assert de_providers["tmdb_link"] is None
        assert de_providers["providers"] == {
            "subscription": [],
            "free": [],
            "free_with_ads": [],
            "rent": [],
            "buy": [],
        }

        # TV empty state
        tv_empty = watch_provider_service.get_tv_watch_providers(1399, country="US")
        assert tv_empty["media_type"] == "tv"
        assert tv_empty["available"] is False

        # Invalid countries & invalid TMDB IDs rejected
        for bad_country in ("", "USA", "12", 123):
            with pytest.raises(ValidationError):
                watch_provider_service.get_movie_watch_providers(550, country=bad_country)  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            watch_provider_service.get_tv_watch_providers(-1, country="US")


# ---------------------------------------------------------------------------
# PART 4: In-flight deduplication, bounded retries & Retry-After 429 handling
# ---------------------------------------------------------------------------


def test_tmdb_retries_transient_errors_and_short_429_respecting_retry_after(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["TMDB_MAX_RETRIES"] = 2
    db_app.config["TMDB_RETRY_BACKOFF_SECONDS"] = 0.05
    db_app.config["TMDB_RETRY_MAX_WAIT_SECONDS"] = 2.0

    sleep_calls = []
    monkeypatch.setattr("app.services.tmdb_service.time.sleep", lambda s: sleep_calls.append(s))

    with db_app.app_context():
        # 1. Transient 503 + Timeout then 200 succeeds cleanly
        attempts = {"count": 0}

        def flaky_get(*args, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return _mock_response(503, {"error": "busy"})
            if attempts["count"] == 2:
                raise requests.exceptions.Timeout("slow")
            return _mock_response(200, {"id": 603, "title": "The Matrix"})

        monkeypatch.setattr("app.services.tmdb_service.requests.get", flaky_get)
        movie = tmdb_service.get_movie_details(603)
        assert movie["title"] == "The Matrix"
        assert attempts["count"] == 3
        assert len(sleep_calls) == 2

        # 2. Short 429 Retry-After=1 sleeps exact Retry-After and recovers
        sleep_calls.clear()
        rl_attempts = {"count": 0}

        def short_429_get(*args, **kwargs):
            rl_attempts["count"] += 1
            if rl_attempts["count"] == 1:
                return _mock_response(429, headers={"Retry-After": "1"})
            return _mock_response(200, {"id": 604, "title": "The Matrix Reloaded"})

        monkeypatch.setattr("app.services.tmdb_service.requests.get", short_429_get)
        recovered = tmdb_service.get_movie_details(604)
        assert recovered["title"] == "The Matrix Reloaded"
        assert sleep_calls == [1.0]

        # 3. Excessive 429 Retry-After=30 fails immediately without sleeping
        sleep_calls.clear()
        monkeypatch.setattr(
            "app.services.tmdb_service.requests.get",
            lambda *a, **kw: _mock_response(429, headers={"Retry-After": "30"}),
        )
        with pytest.raises(RateLimitError) as exc_rl:
            tmdb_service.get_movie_details(605)
        assert exc_rl.value.retry_after == 30
        assert sleep_calls == []

        # 4. Non-retryable 404 fails on first attempt without retries
        not_found_calls = {"count": 0}

        def get_404(*a, **kw):
            not_found_calls["count"] += 1
            return _mock_response(404, {"status_message": "missing"})

        monkeypatch.setattr("app.services.tmdb_service.requests.get", get_404)
        with pytest.raises(NotFoundError):
            tmdb_service.get_movie_details(999999)
        assert not_found_calls["count"] == 1


def test_tmdb_concurrent_identical_requests_deduplicated_in_flight(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    http_calls = {"count": 0}
    http_lock = threading.Lock()
    request_started = threading.Event()
    allow_finish = threading.Event()

    def slow_get(*args, **kwargs):
        with http_lock:
            http_calls["count"] += 1
        request_started.set()
        allow_finish.wait(timeout=3.0)
        return _mock_response(200, {"id": 808, "title": "Concurrent Film"})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", slow_get)

    def worker():
        with db_app.app_context():
            return tmdb_service.get_movie_details(808)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(worker) for _ in range(4)]
        assert request_started.wait(timeout=2.0)
        # Allow sibling threads a moment to attach to the in-flight slot before completing
        time.sleep(0.05)
        allow_finish.set()
        results = [f.result(timeout=3.0) for f in futures]

    assert all(r["title"] == "Concurrent Film" for r in results)
    assert http_calls["count"] == 1
    with db_app.app_context():
        assert mongo.get_db()[MOVIE_CACHE_COLLECTION].count_documents({}) == 1
