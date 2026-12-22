"""Strict release-eligibility tests across all CineMate recommendation sources."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.movie_cache_model import upsert_cache_entry
from app.models.movie_feature_model import upsert_movie_feature
from app.models.user_movie_state_model import upsert_user_movie_state
from app.services import (
    auth_service,
    collaborative_service,
    hidden_gems_service,
    homepage_service,
    movie_feature_service,
    recommendation_service,
    relationship_service,
)
from app.utils.release_eligibility import filter_released_items, is_title_released


def _seed_movie(
    *,
    tmdb_id: int,
    title: str,
    release_date: str | None,
    collection: dict | None = None,
    genres: list[dict] | None = None,
    language: str = "en",
    popularity: float = 40.0,
    vote_average: float = 7.8,
):
    doc = movie_feature_service.extract_features_from_tmdb_payload(
        {
            "id": tmdb_id,
            "title": title,
            "release_date": release_date,
            "belongs_to_collection": collection,
            "genres": genres or [{"id": 28, "name": "Action"}],
            "original_language": language,
            "popularity": popularity,
            "vote_average": vote_average,
            "credits": {"cast": [], "crew": []},
        },
        "movie",
    )
    upsert_movie_feature(tmdb_id, "movie", feature_data=doc)
    return doc


def test_release_eligibility_utility_handles_future_missing_invalid_and_status():
    today = datetime.now(timezone.utc).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()

    assert is_title_released({"release_date": yesterday}, reference_date=today) is True
    assert is_title_released({"release_date": today.isoformat()}, reference_date=today) is True
    assert is_title_released({"release_date": tomorrow}, reference_date=today) is False
    assert is_title_released({"release_date": ""}, reference_date=today) is False
    assert is_title_released({"release_date": None}, reference_date=today) is False
    assert is_title_released({"release_date": "TBA"}, reference_date=today) is False
    assert is_title_released({"release_date": "2025"}, reference_date=today) is False
    assert is_title_released({"release_date": yesterday, "status": "Post Production"}, reference_date=today) is False
    assert is_title_released({"release_date": yesterday, "status": "Released"}, reference_date=today) is True


def test_avengers_doomsday_and_pushpa_exclude_unreleased_sequels_in_unified_feed(db_app, monkeypatch):
    today = datetime.now(timezone.utc).date()
    future_date = (today + timedelta(days=365)).isoformat()
    past_date = (today - timedelta(days=10)).isoformat()

    collections = {
        86311: {
            "id": 86311,
            "name": "The Avengers Collection",
            "parts": [
                {"id": 299536, "title": "Avengers: Infinity War", "release_date": "2018-04-25", "vote_average": 8.2},
                {"id": 299534, "title": "Avengers: Endgame", "release_date": "2019-04-24", "vote_average": 8.3},
                {"id": 1003596, "title": "Avengers: Doomsday", "release_date": past_date, "vote_average": 7.0},
                {"id": 1003598, "title": "Avengers: Secret Wars", "release_date": future_date, "vote_average": 0.0},
            ],
        },
        990863: {
            "id": 990863,
            "name": "Pushpa Collection",
            "parts": [
                {"id": 690957, "title": "Pushpa: The Rise", "release_date": "2021-12-16", "vote_average": 7.4},
                {"id": 857598, "title": "Pushpa 2: The Rule", "release_date": "2024-12-04", "vote_average": 7.2},
                {"id": 1390000, "title": "Pushpa 3: The Rampage", "release_date": future_date, "vote_average": 0.0},
                {"id": 1390001, "title": "Pushpa Spin-Off (TBA)", "release_date": "", "vote_average": 0.0},
            ],
        },
    }
    movies = {
        1003596: {
            "id": 1003596,
            "title": "Avengers: Doomsday",
            "release_date": past_date,
            "belongs_to_collection": {"id": 86311, "name": "The Avengers Collection"},
            "genres": [{"id": 28, "name": "Action"}],
            "original_language": "en",
            "credits": {"cast": [], "crew": []},
        },
        690957: {
            "id": 690957,
            "title": "Pushpa: The Rise",
            "release_date": "2021-12-16",
            "belongs_to_collection": {"id": 990863, "name": "Pushpa Collection"},
            "genres": [{"id": 28, "name": "Action"}],
            "original_language": "te",
            "credits": {"cast": [], "crew": []},
        },
    }

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", lambda tid, **kw: movies[int(tid)])
    monkeypatch.setattr("app.services.tmdb_service.get_collection_details", lambda cid, **kw: collections[int(cid)])
    monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

    with db_app.app_context():
        av = relationship_service.get_intelligent_similar_movies(1003596, "movie")
        av_ids = {it["tmdb_id"] for it in av["items"]}
        assert 299534 in av_ids
        assert 1003598 not in av_ids  # Avengers: Secret Wars excluded

        pu = relationship_service.get_intelligent_similar_movies(690957, "movie")
        pu_ids = {it["tmdb_id"] for it in pu["items"]}
        assert 857598 in pu_ids        # Pushpa 2 (released) included
        assert 1390000 not in pu_ids   # Pushpa 3 (future) excluded
        assert 1390001 not in pu_ids   # Missing release date excluded


def test_cached_recommendations_filter_unreleased_and_recheck_when_release_passes(db_app):
    """Cached entries containing unreleased titles filter them out, and admit them once release date passes."""
    today = datetime.now(timezone.utc).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()

    with db_app.app_context():
        # Seed a cached unified feed containing one released, one future, and one missing-date item
        cache_key = "rel:unified:v2:movie:1003596:en-US:6"
        upsert_cache_entry(
            cache_key=cache_key,
            endpoint="relationship:unified",
            query_params={"tmdb_id": 1003596, "media_type": "movie", "language": "en-US", "limit": 6},
            response_data={
                "local_count": 0,
                "target": {"tmdb_id": 1003596, "media_type": "movie", "title": "Avengers: Doomsday"},
                "items": [
                    {"tmdb_id": 299534, "media_type": "movie", "title": "Avengers: Endgame", "release_date": "2019-04-24", "relationship_type": "prequel", "relationship_label": "Prequel", "explanation": "Prequel."},
                    {"tmdb_id": 1003598, "media_type": "movie", "title": "Avengers: Secret Wars", "release_date": tomorrow, "relationship_type": "direct_sequel", "relationship_label": "Direct Sequel", "explanation": "Future."},
                    {"tmdb_id": 999999, "media_type": "movie", "title": "Untitled Future Film", "release_date": "", "relationship_type": "same_franchise", "relationship_label": "Same Franchise", "explanation": "No date."},
                ],
                "sections": [],
            },
            ttl_seconds=3600,
        )

        res = relationship_service.get_intelligent_similar_movies(1003596, "movie", per_section_limit=6, use_cache=True)
        ids = [it["tmdb_id"] for it in res["items"]]
        assert ids == [299534]

        # Now update cached item's release_date to yesterday (simulating release date having just passed)
        upsert_cache_entry(
            cache_key=cache_key,
            endpoint="relationship:unified",
            query_params={"tmdb_id": 1003596, "media_type": "movie", "language": "en-US", "limit": 6},
            response_data={
                "local_count": 0,
                "target": {"tmdb_id": 1003596, "media_type": "movie", "title": "Avengers: Doomsday"},
                "items": [
                    {"tmdb_id": 299534, "media_type": "movie", "title": "Avengers: Endgame", "release_date": "2019-04-24", "relationship_type": "prequel", "relationship_label": "Prequel", "explanation": "Prequel."},
                    {"tmdb_id": 1003598, "media_type": "movie", "title": "Avengers: Secret Wars", "release_date": yesterday, "relationship_type": "direct_sequel", "relationship_label": "Direct Sequel", "explanation": "Just released."},
                ],
                "sections": [],
            },
            ttl_seconds=3600,
        )
        res_after = relationship_service.get_intelligent_similar_movies(1003596, "movie", per_section_limit=6, use_cache=True)
        assert [it["tmdb_id"] for it in res_after["items"]] == [299534, 1003598]


def test_personalized_hidden_gems_and_routes_exclude_unreleased_movies(db_app, monkeypatch):
    today = datetime.now(timezone.utc).date()
    future_date = (today + timedelta(days=90)).isoformat()
    client = db_app.test_client()

    with db_app.app_context():
        uid = auth_service.register_with_password(
            {"username": "rel_elig_u", "email": "relelig@example.com", "password": "Password123"}
        )["user"]["id"]

        _seed_movie(tmdb_id=299534, title="Avengers: Endgame", release_date="2019-04-24", popularity=80.0)
        _seed_movie(tmdb_id=1003598, title="Avengers: Secret Wars", release_date=future_date, popularity=30.0, vote_average=8.5)
        _seed_movie(tmdb_id=26889, title="Magadheera", release_date="2009-07-31", popularity=25.0, vote_average=8.1)
        _seed_movie(tmdb_id=990002, title="Missing Date Gem", release_date=None, popularity=20.0, vote_average=8.4)

        upsert_user_movie_state(uid, 299534, "movie", updates={"watched": True, "watch_count": 1, "rating": 9.0})

        recs = recommendation_service.get_recommendations(uid, allow_tmdb_fallback=False)
        rec_ids = {it["tmdb_id"] for it in recs["items"]}
        assert 1003598 not in rec_ids
        assert 990002 not in rec_ids
        assert 26889 in rec_ids

        gems = hidden_gems_service.get_hidden_gems(uid)
        gem_ids = {it["tmdb_id"] for it in gems["items"]}
        assert 1003598 not in gem_ids
        assert 990002 not in gem_ids
        assert 26889 in gem_ids

        hp = homepage_service.get_personalised_homepage(uid, allow_tmdb_fallback=False)
        hp_ids = {it["tmdb_id"] for sec in hp["sections"] for it in sec["items"]}
        assert 1003598 not in hp_ids
        assert 990002 not in hp_ids

        collab = collaborative_service.get_collaborative_recommendations(uid, use_cache=False)
        assert all(it["tmdb_id"] not in {1003598, 990002} for it in collab["items"])

        # Route-level /similar and /recommendations also filter unreleased items
        monkeypatch.setattr(
            "app.services.tmdb_service.get_similar_movies",
            lambda tid, **kw: {
                "results": [
                    {"id": 299534, "title": "Avengers: Endgame", "release_date": "2019-04-24"},
                    {"id": 1003598, "title": "Avengers: Secret Wars", "release_date": future_date},
                    {"id": 990002, "title": "Missing Date", "release_date": ""},
                ]
            },
        )
        resp = client.get("/api/movies/1003596/similar")
        assert resp.status_code == 200
        route_ids = [r["id"] for r in resp.get_json()["data"]["results"]]
        assert route_ids == [299534]


def test_theatrical_spotlight_excludes_unreleased_ott_only_and_expired_runs(db_app, monkeypatch):
    today = datetime.now(timezone.utc).date()
    recent = (today - timedelta(days=3)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    expired = (today - timedelta(days=90)).isoformat()

    monkeypatch.setattr(
        "app.services.tmdb_service.get_now_playing_movies",
        lambda **kw: {
            "results": [
                {
                    "id": 1003596,
                    "title": "Avengers: Doomsday",
                    "overview": "Earth's mightiest heroes unite.",
                    "backdrop_path": "/doomsday.jpg",
                    "release_date": recent,
                    "popularity": 1800.0,
                    "genre_ids": [28, 878],
                },
                {
                    "id": 1170608,
                    "title": "Dune: Part Three",
                    "overview": "The epic conclusion.",
                    "backdrop_path": "/dune3.jpg",
                    "release_date": recent,
                    "popularity": 450.0,
                    "genre_ids": [878, 12],
                },
                {
                    "id": 990101,
                    "title": "Future Release",
                    "overview": "Not out yet.",
                    "backdrop_path": "/fut.jpg",
                    "release_date": tomorrow,
                    "popularity": 900.0,
                    "genre_ids": [28],
                },
                {
                    "id": 990102,
                    "title": "OTT Only Movie",
                    "overview": "Streaming exclusive.",
                    "backdrop_path": "/ott.jpg",
                    "release_date": recent,
                    "popularity": 400.0,
                    "genre_ids": [18],
                },
                {
                    "id": 990103,
                    "title": "Old Theatrical Run",
                    "overview": "Already finished run.",
                    "backdrop_path": "/old.jpg",
                    "release_date": expired,
                    "popularity": 500.0,
                    "genre_ids": [28],
                },
            ]
        },
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.get_trending",
        lambda **kw: {"results": [{"id": 1003596}, {"id": 1170608}]},
    )

    def fake_details(mid, **kw):
        mid = int(mid)
        if mid == 990102:
            return {
                "id": mid,
                "status": "Released",
                "release_dates": {
                    "results": [{"iso_3166_1": "IN", "release_dates": [{"type": 4, "release_date": recent}]}]
                },
            }
        return {
            "id": mid,
            "status": "Released",
            "belongs_to_collection": {"id": 1},
            "budget": 200000000,
            "genres": [{"id": 878, "name": "Science Fiction"}],
            "release_dates": {
                "results": [{"iso_3166_1": "IN", "release_dates": [{"type": 3, "release_date": recent}]}]
            },
        }

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", fake_details)

    with db_app.app_context():
        res = recommendation_service.get_theatrical_spotlight(region="IN", use_cache=False)
        ids = [c["id"] for c in res["candidates"]]
        assert ids == [1003596, 1170608]
        assert res["now_showing"] is True
        assert res["spotlight"]["id"] in {1003596, 1170608}


def test_theatrical_spotlight_concurrent_partial_failure_and_cache_lock(db_app, monkeypatch):
    import threading
    import time
    from app.services import job_service
    from app.utils.errors import AppError

    today = datetime.now(timezone.utc).date()
    recent = (today - timedelta(days=2)).isoformat()

    np_calls = 0
    detail_calls = []
    active_details = 0
    max_active_details = 0
    detail_lock = threading.Lock()

    def counting_np(**kw):
        nonlocal np_calls
        np_calls += 1
        return {
            "results": [
                {
                    "id": 2001,
                    "title": "Blockbuster One",
                    "overview": "First film.",
                    "backdrop_path": "/b1.jpg",
                    "release_date": recent,
                    "popularity": 900.0,
                    "genre_ids": [28],
                },
                {
                    "id": 2002,
                    "title": "Failing Detail Film",
                    "overview": "Detail call fails.",
                    "backdrop_path": "/b2.jpg",
                    "release_date": recent,
                    "popularity": 800.0,
                    "genre_ids": [28],
                },
                {
                    "id": 2003,
                    "title": "Blockbuster Three",
                    "overview": "Third film.",
                    "backdrop_path": "/b3.jpg",
                    "release_date": recent,
                    "popularity": 700.0,
                    "genre_ids": [878],
                },
            ]
        }

    monkeypatch.setattr("app.services.tmdb_service.get_now_playing_movies", counting_np)
    monkeypatch.setattr(
        "app.services.tmdb_service.get_trending",
        lambda **kw: {"results": [{"id": 2001}, {"id": 2003}]},
    )

    def concurrent_details(mid, **kw):
        nonlocal active_details, max_active_details
        mid = int(mid)
        with detail_lock:
            active_details += 1
            max_active_details = max(max_active_details, active_details)
            detail_calls.append(mid)
        try:
            time.sleep(0.05)
            if mid == 2002:
                raise AppError("Simulated TMDB timeout for 2002", status_code=504)
            return {
                "id": mid,
                "status": "Released",
                "belongs_to_collection": {"id": mid},
                "budget": 100_000_000,
                "genres": [{"id": 28, "name": "Action"}],
                "release_dates": {
                    "results": [{"iso_3166_1": "IN", "release_dates": [{"type": 3, "release_date": recent}]}]
                },
            }
        finally:
            with detail_lock:
                active_details -= 1

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", concurrent_details)

    with db_app.app_context():
        # Concurrent calls with use_cache=True should deduplicate TMDB fetches via per-key lock + app_cache
        results = []
        errors = []

        def worker():
            try:
                with db_app.app_context():
                    results.append(recommendation_service.get_theatrical_spotlight(region="IN", use_cache=True))
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        assert len(results) == 3
        assert np_calls == 1
        assert max_active_details >= 2
        # 2001 (rank 0, pop 900) > 2003 (rank 1, pop 700) > 2002 (partial fallback without detail boost)
        assert [c["id"] for c in results[0]["candidates"]] == [2001, 2003, 2002]
        assert results[0]["candidates"] == results[1]["candidates"] == results[2]["candidates"]

        # Maintenance job pre-warm runs idempotently without duplicate TMDB bursts
        maint = job_service.run_maintenance_jobs()
        assert np_calls == 1
        assert any(j.get("job_type") == "spotlight_prewarm" for j in maint.get("processed") or [])
