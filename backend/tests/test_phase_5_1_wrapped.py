"""Tests for Phase 5.1: CineMate Wrapped Analytics & Personality Evolution."""

from __future__ import annotations

from datetime import datetime, timezone

from app.models import record_activity_event, upsert_movie_feature, upsert_user_movie_state


def _login_user(client, monkeypatch, *, sub: str, email: str, name: str, username: str):
    token_nonce_holder = {"nonce": ""}

    def fake_verify_oauth2_token(token, req, audience):
        return {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/avatar.png",
            "nonce": token_nonce_holder["nonce"],
        }

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify_oauth2_token,
    )
    init_res = client.get("/api/auth/google/init")
    init_data = init_res.get_json()["data"]
    token_nonce_holder["nonce"] = init_data["nonce"]
    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"token-{sub}", "state": init_data["state"]},
    )
    assert login_res.status_code in {200, 201}
    payload = login_res.get_json()["data"]
    csrf = payload["csrf_token"]
    u_res = client.patch(
        "/api/users/username",
        json={"username": username},
        headers={"X-CSRF-Token": csrf},
    )
    assert u_res.status_code == 200
    return u_res.get_json()["data"]["user"], csrf


def test_wrapped_requires_auth_and_handles_empty_history(db_app, monkeypatch):
    anon = db_app.test_client()
    assert anon.get("/api/wrapped").status_code == 401

    client = db_app.test_client()
    _login_user(client, monkeypatch, sub="w-empty", email="we@example.com", name="Empty", username="w_empty")

    res = client.get("/api/wrapped?period=year")
    assert res.status_code == 200
    wrapped = res.get_json()["data"]["wrapped"]
    assert wrapped["insufficient_data"] is True
    assert wrapped["viewing_stats"]["unique_movies_watched"] == 0
    assert wrapped["viewing_stats"]["unique_tv_watched"] == 0
    assert wrapped["viewing_stats"]["total_rewatches"] == 0
    assert wrapped["evolution"]["insufficient_data"] is True


def test_wrapped_unique_counts_rewatches_watchlist_exclusion_and_evolution(db_app, monkeypatch):
    client = db_app.test_client()
    user, csrf = _login_user(
        client, monkeypatch, sub="w-full", email="wf@example.com", name="Cinephile", username="w_full"
    )
    uid = user["id"]

    with db_app.app_context():
        # Seed movie and TV features
        for tid, mtype, title, genres, director, actor, lang, year in [
            (101, "movie", "Action Blast", [{"id": 28, "name": "Action"}], "Director A", "Actor X", "en", 2022),
            (102, "movie", "Action Two", [{"id": 28, "name": "Action"}], "Director A", "Actor X", "en", 2021),
            (103, "movie", "Action Three", [{"id": 28, "name": "Action"}], "Director A", "Actor Y", "en", 2020),
            (201, "movie", "Mind Maze", [{"id": 53, "name": "Thriller"}], "Director B", "Actor Z", "ko", 2019),
            (202, "movie", "Silent Clue", [{"id": 53, "name": "Thriller"}], "Director B", "Actor Z", "ko", 2023),
            (203, "tv", "Dark Signal", [{"id": 53, "name": "Thriller"}], "Director B", "Actor Z", "de", 2024),
            (301, "movie", "Watchlist Only", [{"id": 35, "name": "Comedy"}], "Director C", "Actor W", "en", 2024),
        ]:
            upsert_movie_feature(
                tid,
                mtype,
                feature_data={
                    "title": title,
                    "genres": genres,
                    "directors": [{"id": tid * 10, "name": director}],
                    "cast": [{"id": tid * 100, "name": actor}],
                    "original_language": lang,
                    "release_year": year,
                    "poster_path": f"/{tid}.jpg",
                    "popularity": 50.0,
                },
            )

        # Previous month (Nov 2026): 3 Action movies
        for day, tid in [(2, 101), (3, 102), (4, 103)]:
            dt = datetime(2026, 11, day, 18, 0, tzinfo=timezone.utc)
            record_activity_event(user_id=uid, tmdb_id=tid, media_type="movie", event_type="watched", occurred_at=dt)

        # Current month (Dec 2026): 2 Thriller movies + 1 Thriller TV show + 1 rewatch + 1 duplicate watched + 1 watchlist_added
        for day, tid, mtype, etype in [
            (1, 201, "movie", "watched"),
            (1, 201, "movie", "watched"),  # duplicate watched should not inflate unique/event count
            (2, 202, "movie", "watched"),
            (3, 203, "tv", "watched"),
            (4, 201, "movie", "rewatched"),  # consecutive streak days 1,2,3,4 -> 4 days!
            (5, 301, "movie", "watchlist_added"),  # must NOT count as watched!
        ]:
            dt = datetime(2026, 12, day, 20, 0, tzinfo=timezone.utc)
            record_activity_event(user_id=uid, tmdb_id=tid, media_type=mtype, event_type=etype, occurred_at=dt)
            if etype == "watched":
                upsert_user_movie_state(uid, tid, mtype, updates={"watched": True, "watch_count": 1})

    # Publish a review in current period
    rev_res = client.post(
        "/api/movies/201/reviews",
        json={"media_type": "movie", "title": "Tense", "body": "Gripping thriller."},
        headers={"X-CSRF-Token": csrf},
    )
    assert rev_res.status_code == 201

    # Query Dec 2026 monthly Wrapped
    res = client.get("/api/wrapped?period=month&year=2026&month=12&refresh=true")
    assert res.status_code == 200
    w = res.get_json()["data"]["wrapped"]
    assert w["insufficient_data"] is False

    stats = w["viewing_stats"]
    assert stats["unique_movies_watched"] == 2
    assert stats["unique_tv_watched"] == 1
    assert stats["total_unique_titles"] == 3
    assert stats["total_watch_events"] == 4
    assert stats["total_rewatches"] == 1
    assert stats["longest_streak_days"] == 4

    assert w["preferences"]["top_genres"][0]["name"] == "Thriller"
    assert w["preferences"]["favourite_directors"][0]["name"] == "Director B"
    assert w["behaviour"]["most_revisited"]["tmdb_id"] == 201
    assert w["behaviour"]["reviews_count"] == 1

    # Evolution compares Dec 2026 (Thriller / non-English) vs Nov 2026 (Action / English)
    evo = w["evolution"]
    assert evo["insufficient_data"] is False
    assert len(evo["shifts"]) > 0
    assert any(s["label"] == "Thriller" and s["direction"] == "increased" for s in evo["shifts"])

    # Invalid period & custom date validation
    assert client.get("/api/wrapped?period=decade").status_code == 400
    assert client.get("/api/wrapped?period=custom&start_date=2026-12-10&end_date=2026-12-01").status_code == 400
    assert w["personality"]["scope"] == "lifetime"


def test_wrapped_leap_year_boundaries_same_day_streak_missing_metadata_and_cache_invalidation(
    db_app, monkeypatch
):
    client = db_app.test_client()
    user, csrf = _login_user(
        client, monkeypatch, sub="w-edge", email="wedge@example.com", name="Edge", username="w_edge"
    )
    uid = user["id"]

    with db_app.app_context():
        # Leap-year Feb 2024: include Feb 28, Feb 29 (twice on same UTC day!), exclude Mar 1 00:00:00Z
        # Also intentionally omit movie_features for tmdb_id=901 to verify no fabricated genres/directors
        for dt, tid, mtype in [
            (datetime(2024, 1, 31, 23, 59, 59, tzinfo=timezone.utc), 900, "movie"),  # outside Feb
            (datetime(2024, 2, 28, 10, 0, 0, tzinfo=timezone.utc), 901, "movie"),
            (datetime(2024, 2, 29, 9, 0, 0, tzinfo=timezone.utc), 902, "movie"),
            (datetime(2024, 2, 29, 21, 0, 0, tzinfo=timezone.utc), 903, "tv"),  # same day as 902
            (datetime(2024, 3, 1, 0, 0, 0, tzinfo=timezone.utc), 904, "movie"),  # outside Feb
        ]:
            record_activity_event(user_id=uid, tmdb_id=tid, media_type=mtype, event_type="watched", occurred_at=dt)

    feb_res = client.get("/api/wrapped?period=month&year=2024&month=2")
    assert feb_res.status_code == 200
    feb_w = feb_res.get_json()["data"]["wrapped"]
    assert feb_w["period"]["start_date"] == "2024-02-01"
    assert feb_w["period"]["end_date"] == "2024-02-29"
    # 901 (movie), 902 (movie), 903 (tv) — 900 and 904 excluded!
    assert feb_w["viewing_stats"]["unique_movies_watched"] == 2
    assert feb_w["viewing_stats"]["unique_tv_watched"] == 1
    # Feb 28 + Feb 29 (even with 2 watches on Feb 29) = 2-day streak!
    assert feb_w["viewing_stats"]["longest_streak_days"] == 2
    # Missing movie_features does not fabricate genres/directors/actors
    assert feb_w["preferences"]["top_genres"] == []
    assert feb_w["preferences"]["favourite_directors"] == []
    assert feb_w["preferences"]["favourite_actors"] == []

    # Cache invalidation test: initial current-year Wrapped (0 watches) -> mark watched -> cache invalidated!
    now_year = datetime.now(timezone.utc).year
    res_before = client.get(f"/api/wrapped?period=year&year={now_year}")
    assert res_before.get_json()["data"]["wrapped"]["viewing_stats"]["unique_movies_watched"] == 0

    assert (
        client.put(
            "/api/activity/movies/27205/watched",
            json={"media_type": "movie"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    res_after = client.get(f"/api/wrapped?period=year&year={now_year}")
    assert res_after.get_json()["data"]["wrapped"]["viewing_stats"]["unique_movies_watched"] == 1

    # remove_watched also invalidates cache cleanly without error
    assert (
        client.delete(
            "/api/activity/movies/27205/watched?media_type=movie",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    res_after_remove = client.get(f"/api/wrapped?period=year&year={now_year}")
    assert res_after_remove.status_code == 200


def test_wrapped_reads_nested_gist_personality_and_handles_missing_gist(db_app, monkeypatch):
    from bson import ObjectId
    from app.extensions import mongo
    from app.models.user_model import USER_COLLECTION, utc_now
    from app.services import ai_gist_service, wrapped_service

    with db_app.app_context():
        uid = ObjectId()
        now = utc_now()
        mongo.get_db()[USER_COLLECTION].insert_one(
            {
                "_id": uid,
                "email": "wrapped_gist@example.com",
                "username": "wrapped_gist",
                "display_name": "Wrapped Gist",
                "account_status": "active",
                "created_at": now,
                "updated_at": now,
            }
        )

        # 1. Populated nested gist object
        monkeypatch.setattr(
            ai_gist_service,
            "get_or_generate_gist",
            lambda *_args, **_kwargs: {
                "confidence": 0.85,
                "insufficient_activity": False,
                "gist": {
                    "headline": "Certified Sci-Fi Menace",
                    "verdict_line": "No cap, blud lives in IMAX.",
                    "observations": ["Obs 1", "Obs 2", "Obs 3", "Obs 4"],
                },
            },
        )
        wrapped_service.invalidate_user_wrapped_cache(uid)
        populated = wrapped_service.build_user_wrapped(uid, period="year")
        assert populated["personality"]["title"] == "Certified Sci-Fi Menace"
        assert populated["personality"]["punchline"] == "No cap, blud lives in IMAX."
        assert populated["personality"]["allegations"] == ["Obs 1", "Obs 2", "Obs 3"]
        assert populated["personality"]["confidence"] == 0.85
        assert populated["personality"]["insufficient_activity"] is False

        # 2. Missing / empty gist object
        monkeypatch.setattr(
            ai_gist_service,
            "get_or_generate_gist",
            lambda *_args, **_kwargs: {},
        )
        wrapped_service.invalidate_user_wrapped_cache(uid)
        missing = wrapped_service.build_user_wrapped(uid, period="year")
        assert missing["personality"]["title"] == ""
        assert missing["personality"]["punchline"] == ""
        assert missing["personality"]["allegations"] == []
        assert missing["personality"]["confidence"] == 0.0
        assert missing["personality"]["insufficient_activity"] is True
