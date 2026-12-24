"""Tests for Community Verdict aggregation, interactive voting, review sync, and protections."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from app.extensions import mongo
from app.models import USER_MOVIE_STATES_COLLECTION


def _login_user(db_app, monkeypatch, *, sub: str, email: str, name: str, username: str):
    client = db_app.test_client()
    init_res = client.get("/api/auth/google/init")
    assert init_res.status_code == 200
    init_data = init_res.get_json()["data"]
    nonce = init_data["nonce"]
    state = init_data["state"]

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/avatar.png",
            "iss": "https://accounts.google.com",
            "aud": "test-google-client-id.apps.googleusercontent.com",
            "exp": (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
            "nonce": nonce,
        },
    )
    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"tok-{sub}", "state": state},
    )
    assert login_res.status_code in (200, 201)
    csrf = login_res.get_json()["data"]["csrf_token"]
    user = login_res.get_json()["data"]["user"]

    client.patch(
        "/api/users/username",
        json={"username": username},
        headers={"X-CSRF-Token": csrf},
    )
    return client, csrf, user


def _mock_released_tmdb(monkeypatch, release_date: str = "2019-04-24"):
    def fake_get(url, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "id": 299534,
            "title": "Avengers: Endgame",
            "name": "Game of Thrones",
            "release_date": release_date,
            "first_air_date": release_date,
            "status": "Released",
            "genres": [{"id": 28, "name": "Action"}],
        }
        return resp

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)


def test_verdict_summary_zero_votes(db_app):
    client = db_app.test_client()
    res = client.get("/api/movies/299534/verdict-summary?media_type=movie")
    assert res.status_code == 200
    summary = res.get_json()["data"]["verdict_summary"]
    assert summary["total_votes"] == 0
    assert summary["leading_percentage"] == 0
    assert summary["leading_verdict"] is None
    assert summary["user_verdict_id"] is None
    assert [
        (c["verdict_id"], c["label"], c["color"], c["count"], c["percentage"])
        for c in summary["categories"]
    ] == [
        ("masterpiece", "Masterpiece", "#eab308", 0, 0),
        ("worth_it", "Worth Watching", "#10b981", 0, 0),
        ("one_time_watch", "One-Time Watch", "#3b82f6", 0, 0),
        ("skip", "Skip", "#ef4444", 0, 0),
    ]


def test_verdict_vote_create_change_remove_and_idempotency(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    _mock_released_tmdb(monkeypatch)
    client, csrf, _ = _login_user(
        db_app, monkeypatch, sub="v-1", email="v1@example.com", name="User One", username="verdict_one"
    )
    headers = {"X-CSRF-Token": csrf}

    # First vote
    r1 = client.put(
        "/api/movies/299534/verdict",
        json={"verdict_id": "worth_it", "media_type": "movie"},
        headers=headers,
    )
    assert r1.status_code == 200
    s1 = r1.get_json()["data"]["verdict_summary"]
    assert s1["total_votes"] == 1
    assert s1["leading_percentage"] == 100
    assert s1["leading_verdict"]["label"] == "Worth Watching"
    assert s1["user_verdict_id"] == "worth_it"

    # Idempotent repeat vote does not double-count
    r2 = client.put(
        "/api/movies/299534/verdict",
        json={"verdict_id": "worth_it", "media_type": "movie"},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.get_json()["data"]["verdict_summary"]["total_votes"] == 1

    # Change vote
    r3 = client.put(
        "/api/movies/299534/verdict",
        json={"verdict_id": "masterpiece", "media_type": "movie"},
        headers=headers,
    )
    assert r3.status_code == 200
    s3 = r3.get_json()["data"]["verdict_summary"]
    assert s3["total_votes"] == 1
    assert s3["user_verdict_id"] == "masterpiece"
    assert s3["leading_verdict"]["label"] == "Masterpiece"
    counts = {c["verdict_id"]: c["count"] for c in s3["categories"]}
    assert counts == {"masterpiece": 1, "worth_it": 0, "one_time_watch": 0, "skip": 0}

    # Remove vote
    r4 = client.delete("/api/movies/299534/verdict?media_type=movie", headers=headers)
    assert r4.status_code == 200
    s4 = r4.get_json()["data"]["verdict_summary"]
    assert s4["total_votes"] == 0
    assert s4["user_verdict_id"] is None
    assert s4["leading_verdict"] is None


def test_verdict_largest_remainder_and_movie_tv_separation(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    _mock_released_tmdb(monkeypatch)

    c1, csrf1, _ = _login_user(
        db_app, monkeypatch, sub="sep-1", email="sep1@example.com", name="Sep 1", username="sep_one"
    )
    c2, csrf2, _ = _login_user(
        db_app, monkeypatch, sub="sep-2", email="sep2@example.com", name="Sep 2", username="sep_two"
    )
    c3, csrf3, _ = _login_user(
        db_app, monkeypatch, sub="sep-3", email="sep3@example.com", name="Sep 3", username="sep_three"
    )

    assert c1.put(
        "/api/movies/1399/verdict",
        json={"verdict_id": "masterpiece", "media_type": "movie"},
        headers={"X-CSRF-Token": csrf1},
    ).status_code == 200
    assert c2.put(
        "/api/movies/1399/verdict",
        json={"verdict_id": "worth_it", "media_type": "movie"},
        headers={"X-CSRF-Token": csrf2},
    ).status_code == 200
    assert c3.put(
        "/api/movies/1399/verdict",
        json={"verdict_id": "skip", "media_type": "movie"},
        headers={"X-CSRF-Token": csrf3},
    ).status_code == 200

    # Same TMDB ID 1399 as TV show must remain isolated
    tv_res = c1.put(
        "/api/movies/1399/verdict",
        json={"verdict_id": "one_time_watch", "media_type": "tv"},
        headers={"X-CSRF-Token": csrf1},
    )
    assert tv_res.status_code == 200
    tv_summary = tv_res.get_json()["data"]["verdict_summary"]
    assert tv_summary["media_type"] == "tv"
    assert tv_summary["total_votes"] == 1
    assert tv_summary["leading_verdict"]["verdict_id"] == "one_time_watch"

    movie_summary = c1.get("/api/movies/1399/verdict-summary?media_type=movie").get_json()["data"][
        "verdict_summary"
    ]
    assert movie_summary["total_votes"] == 3
    pcts = {c["verdict_id"]: c["percentage"] for c in movie_summary["categories"]}
    assert sum(pcts.values()) == 100
    assert pcts["one_time_watch"] == 0


def test_unreleased_title_verdict_vote_rejected(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    future_date = (datetime.now(timezone.utc) + timedelta(days=90)).strftime("%Y-%m-%d")
    _mock_released_tmdb(monkeypatch, release_date=future_date)

    client, csrf, _ = _login_user(
        db_app, monkeypatch, sub="up-1", email="up1@example.com", name="Upcoming", username="up_one"
    )
    res = client.put(
        "/api/movies/999001/verdict",
        json={"verdict_id": "worth_it", "media_type": "movie"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 400


def test_review_sync_and_user_blocking_exclusion(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    _mock_released_tmdb(monkeypatch)

    c1, csrf1, u1 = _login_user(
        db_app, monkeypatch, sub="blk-1", email="blk1@example.com", name="Alice", username="alice_v"
    )
    c2, csrf2, u2 = _login_user(
        db_app, monkeypatch, sub="blk-2", email="blk2@example.com", name="Bob", username="bob_v"
    )

    # Bob writes a review with verdict_id="worth_it"
    create_res = c2.post(
        "/api/movies/299534/reviews",
        json={
            "media_type": "movie",
            "title": "Solid watch",
            "body": "Really enjoyed the pacing and climax.",
            "verdict_id": "worth_it",
            "contains_spoilers": False,
        },
        headers={"X-CSRF-Token": csrf2},
    )
    assert create_res.status_code == 201
    review_id = create_res.get_json()["data"]["review"]["id"]

    # Verdict summary includes Bob's vote, and user_movie_states synced
    s_before = c1.get("/api/movies/299534/verdict-summary?media_type=movie").get_json()["data"][
        "verdict_summary"
    ]
    assert s_before["total_votes"] == 1
    assert s_before["leading_verdict"]["verdict_id"] == "worth_it"

    db = mongo.get_db()
    state_doc = db[USER_MOVIE_STATES_COLLECTION].find_one(
        {"tmdb_id": 299534, "media_type": "movie", "verdict_id": "worth_it"}
    )
    assert state_doc is not None

    # Alice blocks Bob -> Bob's vote is excluded from Alice's verdict summary
    blk_res = c1.post(f"/api/users/{u2['id']}/block", headers={"X-CSRF-Token": csrf1})
    assert blk_res.status_code in (200, 201)

    s_blocked = c1.get("/api/movies/299534/verdict-summary?media_type=movie").get_json()["data"][
        "verdict_summary"
    ]
    assert s_blocked["total_votes"] == 0

    # Bob updates and then deletes his review -> verdict clears
    upd_res = c2.put(
        f"/api/reviews/{review_id}",
        json={"verdict_id": "masterpiece"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert upd_res.status_code == 200
    s_bob = c2.get("/api/movies/299534/verdict-summary?media_type=movie").get_json()["data"][
        "verdict_summary"
    ]
    assert s_bob["user_verdict_id"] == "masterpiece"

    del_res = c2.delete(f"/api/reviews/{review_id}", headers={"X-CSRF-Token": csrf2})
    assert del_res.status_code == 200
    s_after_del = c2.get("/api/movies/299534/verdict-summary?media_type=movie").get_json()["data"][
        "verdict_summary"
    ]
    assert s_after_del["total_votes"] == 0
    assert s_after_del["user_verdict_id"] is None


def test_malformed_movie_cache_entry_and_none_user_prefs_do_not_500(db_app, monkeypatch):
    from bson import ObjectId
    from app.models import USER_COLLECTION
    from app.models.movie_cache_model import MOVIE_CACHE_COLLECTION, get_cached_response

    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    _mock_released_tmdb(monkeypatch)
    client, csrf, user = _login_user(
        db_app, monkeypatch, sub="pref-1", email="pref1@example.com", name="Pref", username="pref_one"
    )

    # Simulate legacy user document with null preferred_country / preferred_language
    db = mongo.get_db()
    db[USER_COLLECTION].update_one(
        {"_id": ObjectId(user["id"])},
        {"$set": {"preferred_country": None, "preferred_language": None}},
    )

    # Simulate malformed cache entry missing expires_at
    db[MOVIE_CACHE_COLLECTION].insert_one(
        {"cache_key": "bad-key", "endpoint": "/movie/popular", "expires_at": None}
    )
    assert get_cached_response("bad-key", db=db) is None
    assert db[MOVIE_CACHE_COLLECTION].find_one({"cache_key": "bad-key"}) is None

    # Authenticated popular request should succeed (200) rather than failing on "None"
    res = client.get("/api/movies/popular?page=1")
    assert res.status_code == 200
