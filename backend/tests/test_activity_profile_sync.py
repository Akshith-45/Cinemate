"""Tests for activity -> taste-profile incremental sync and profile activity endpoint."""

from __future__ import annotations

from app.models import get_taste_profile, upsert_movie_feature


def _login_user(client, monkeypatch, *, sub: str, email: str, name: str):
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
    return payload["user"], payload["csrf_token"]


def test_activity_mutations_sync_taste_profile_and_profile_activity_privacy(db_app, monkeypatch):
    with db_app.app_context():
        upsert_movie_feature(
            27205,
            "movie",
            feature_data={
                "title": "Inception",
                "release_year": 2010,
                "genres": [{"id": 878, "name": "Science Fiction"}],
                "normalized_tags": ["genre:science_fiction", "lang:en", "decade:2010s"],
            },
        )
        upsert_movie_feature(
            70523,
            "tv",
            feature_data={
                "title": "Dark",
                "release_year": 2017,
                "genres": [{"id": 9648, "name": "Mystery"}],
                "normalized_tags": ["genre:mystery", "lang:de", "decade:2010s"],
            },
        )

    client_a = db_app.test_client()
    user_a, csrf_a = _login_user(client_a, monkeypatch, sub="act-a", email="acta@example.com", name="Act A")

    # Mark movie watched + rewatch + rate; add TV to watchlist (separate media types)
    assert (
        client_a.put(
            "/api/activity/movies/27205/watched",
            headers={"X-CSRF-Token": csrf_a},
            json={"media_type": "movie"},
        ).status_code
        == 200
    )
    assert (
        client_a.post(
            "/api/activity/movies/27205/rewatch",
            headers={"X-CSRF-Token": csrf_a},
            json={"media_type": "movie"},
        ).status_code
        == 200
    )
    assert (
        client_a.put(
            "/api/activity/movies/27205/rating",
            headers={"X-CSRF-Token": csrf_a},
            json={"media_type": "movie", "rating": 9.0},
        ).status_code
        == 200
    )
    assert (
        client_a.put(
            "/api/activity/movies/70523/watchlist",
            headers={"X-CSRF-Token": csrf_a},
            json={"media_type": "tv"},
        ).status_code
        == 200
    )

    # Verify taste profile updated automatically
    with db_app.app_context():
        tp = get_taste_profile(user_a["id"])
        assert tp is not None
        assert "genre:science_fiction" in tp["net_tag_scores"]

    # Profile activity endpoint returns accurate counts and category items
    watched_res = client_a.get(f"/api/activity/users/{user_a['id']}?category=watched&media_type=movie")
    assert watched_res.status_code == 200
    watched_data = watched_res.get_json()["data"]
    assert watched_data["counts"] == {"watched": 1, "watchlist": 1, "rewatched": 1, "ratings": 1}
    assert watched_data["items"][0]["tmdb_id"] == 27205
    assert watched_data["items"][0]["watch_count"] == 2

    watchlist_res = client_a.get(f"/api/activity/users/{user_a['id']}?category=watchlist&media_type=tv")
    assert watchlist_res.status_code == 200
    assert watchlist_res.get_json()["data"]["items"][0]["tmdb_id"] == 70523

    # Hide watchlist from others -> other user gets 403 on watchlist, 200 on watched
    assert (
        client_a.patch(
            "/api/users/privacy",
            headers={"X-CSRF-Token": csrf_a},
            json={"show_watchlist": False},
        ).status_code
        == 200
    )
    client_b = db_app.test_client()
    _login_user(client_b, monkeypatch, sub="act-b", email="actb@example.com", name="Act B")

    assert client_b.get(f"/api/activity/users/{user_a['id']}?category=watched").status_code == 200
    assert client_b.get(f"/api/activity/users/{user_a['id']}?category=watchlist").status_code == 403
