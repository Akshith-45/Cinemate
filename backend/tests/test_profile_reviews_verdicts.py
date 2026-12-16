"""Tests for Profile & Reviews experience, user review listing, and dynamic verdicts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from app.extensions import mongo
from app.models import USER_MOVIE_STATES_COLLECTION, VERDICTS_COLLECTION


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


def test_dynamic_verdicts_review_snapshot_disabled_and_missing_verdicts(
    db_app, monkeypatch
):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    client, csrf, user = _login_user(
        db_app, monkeypatch, sub="rev-sub-1", email="rev1@example.com", name="Alex Rivera", username="alex_cine"
    )
    headers = {"X-CSRF-Token": csrf}

    def fake_tmdb_get(url, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        if url.endswith("/movie/550"):
            resp.json.return_value = {
                "id": 550,
                "title": "Fight Club",
                "release_date": "1999-10-15",
                "poster_path": "/fc.jpg",
            }
        elif url.endswith("/tv/1399"):
            resp.json.return_value = {
                "id": 1399,
                "name": "Game of Thrones",
                "first_air_date": "2011-04-17",
                "poster_path": "/got.jpg",
            }
        else:
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_tmdb_get)

    # 1. GET /api/verdicts returns seeded active verdicts ordered by display_order
    verdicts_res = client.get("/api/verdicts")
    assert verdicts_res.status_code == 200
    verdicts = verdicts_res.get_json()["data"]["verdicts"]
    assert [v["verdict_id"] for v in verdicts] == [
        "masterpiece",
        "worth_it",
        "one_time_watch",
        "skip",
    ]

    # 2. Create movie review with active verdict -> stores snapshot & verdict, does NOT mark watched
    r1 = client.post(
        "/api/movies/550/reviews",
        json={
            "media_type": "movie",
            "title": "Unforgettable Twist",
            "body": "Sharp direction and iconic performances.",
            "verdict_id": "masterpiece",
            "contains_spoilers": False,
        },
        headers=headers,
    )
    assert r1.status_code == 201
    rev1 = r1.get_json()["data"]["review"]
    assert rev1["verdict_id"] == "masterpiece"
    assert rev1["verdict"]["name"] == "Masterpiece"
    assert rev1["movie_snapshot"]["title"] == "Fight Club"
    assert rev1["movie_snapshot"]["release_year"] == 1999
    assert rev1["movie_snapshot"]["poster_path"] == "/fc.jpg"

    with db_app.app_context():
        state_doc = mongo.get_db()[USER_MOVIE_STATES_COLLECTION].find_one(
            {"tmdb_id": 550, "media_type": "movie"}
        )
        assert state_doc is None or state_doc.get("watched") is False

    # 3. Disable 'masterpiece' via DB (simulating admin disabling verdict)
    with db_app.app_context():
        mongo.get_db()[VERDICTS_COLLECTION].update_one(
            {"verdict_id": "masterpiece"},
            {"$set": {"is_active": False}},
        )

    # Active verdicts endpoint omits disabled verdict
    active_after = client.get("/api/verdicts").get_json()["data"]["verdicts"]
    assert all(v["verdict_id"] != "masterpiece" for v in active_after)

    # New review with disabled verdict is rejected (400)
    bad_create = client.post(
        "/api/movies/1399/reviews",
        json={
            "media_type": "tv",
            "body": "Trying disabled verdict.",
            "verdict_id": "masterpiece",
        },
        headers=headers,
    )
    assert bad_create.status_code == 400

    # Existing review STILL retains its assigned disabled verdict & allows editing body
    fetched = client.get(f"/api/reviews/{rev1['id']}").get_json()["data"]["review"]
    assert fetched["verdict"]["verdict_id"] == "masterpiece"
    assert fetched["verdict"]["is_active"] is False

    edited = client.put(
        f"/api/reviews/{rev1['id']}",
        json={"body": "Updated review body keeping existing disabled verdict.", "verdict_id": "masterpiece"},
        headers=headers,
    )
    assert edited.status_code == 200
    assert edited.get_json()["data"]["review"]["verdict"]["verdict_id"] == "masterpiece"

    # 4. Missing verdict metadata returns verdict=None safely
    with db_app.app_context():
        mongo.get_db()[VERDICTS_COLLECTION].delete_one({"verdict_id": "masterpiece"})
    after_delete = client.get(f"/api/reviews/{rev1['id']}").get_json()["data"]["review"]
    assert after_delete["verdict_id"] == "masterpiece"
    assert after_delete["verdict"] is None


def test_user_reviews_listing_filters_search_pagination_and_privacy(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-test-token"
    author_client, author_csrf, author = _login_user(
        db_app, monkeypatch, sub="auth-sub", email="author@example.com", name="Author", username="author_one"
    )
    viewer_client, _, _ = _login_user(
        db_app, monkeypatch, sub="view-sub", email="viewer@example.com", name="Viewer", username="viewer_one"
    )

    def fake_tmdb_get(url, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        if url.endswith("/movie/10"):
            resp.json.return_value = {"id": 10, "title": "Inception", "release_date": "2010-07-16", "poster_path": "/inc.jpg"}
        elif url.endswith("/movie/11"):
            resp.json.return_value = {"id": 11, "title": "Interstellar", "release_date": "2014-11-07", "poster_path": "/int.jpg"}
        elif url.endswith("/tv/20"):
            resp.json.return_value = {"id": 20, "name": "Dark", "first_air_date": "2017-12-01", "poster_path": "/dark.jpg"}
        else:
            resp.json.return_value = {}
        return resp

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_tmdb_get)
    headers = {"X-CSRF-Token": author_csrf}

    assert author_client.post(
        "/api/movies/10/reviews",
        json={"media_type": "movie", "body": "Dream layers are brilliant.", "verdict_id": "worth_it"},
        headers=headers,
    ).status_code == 201
    assert author_client.post(
        "/api/movies/11/reviews",
        json={"media_type": "movie", "body": "Stunning space epic.", "verdict_id": "worth_it"},
        headers=headers,
    ).status_code == 201
    assert author_client.post(
        "/api/movies/20/reviews",
        json={"media_type": "tv", "body": "Mind-bending time travel series.", "verdict_id": "worth_it"},
        headers=headers,
    ).status_code == 201

    # Profile stats include total review count
    profile_data = author_client.get("/api/users/profile").get_json()["data"]["user"]
    assert profile_data["stats"]["reviews_count"] == 3
    assert profile_data["stats"]["followers_count"] == 0

    # All reviews with pagination (limit=2)
    p1 = viewer_client.get(f"/api/users/{author['id']}/reviews?page=1&limit=2")
    assert p1.status_code == 200
    d1 = p1.get_json()["data"]
    assert d1["total_count"] == 3
    assert d1["count"] == 2
    assert d1["has_more"] is True

    p2 = viewer_client.get(f"/api/users/{author['id']}/reviews?page=2&limit=2")
    assert p2.get_json()["data"]["count"] == 1
    assert p2.get_json()["data"]["has_more"] is False

    # Filter by media_type=tv
    tv_only = viewer_client.get(f"/api/users/{author['id']}/reviews?media_type=tv").get_json()["data"]
    assert tv_only["total_count"] == 1
    assert tv_only["items"][0]["movie_snapshot"]["title"] == "Dark"

    # Search within user's reviews by movie title
    search_res = viewer_client.get(f"/api/users/{author['id']}/reviews?search=Interstellar").get_json()["data"]
    assert search_res["total_count"] == 1
    assert search_res["items"][0]["tmdb_id"] == 11

    # Privacy check: show_reviews=False hides from viewer (403) while owner still sees own reviews (200)
    author_client.patch("/api/users/privacy", json={"show_reviews": False}, headers=headers)
    assert viewer_client.get(f"/api/users/{author['id']}/reviews").status_code == 403
    assert author_client.get(f"/api/users/{author['id']}/reviews").status_code == 200
