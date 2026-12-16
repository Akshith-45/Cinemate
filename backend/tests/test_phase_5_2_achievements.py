"""Tests for Phase 5.2: Badges, Achievements, Monthly Challenges & Friend Leaderboards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import upsert_cache_entry, upsert_movie_feature
from app.models.challenge_model import MONTHLY_CHALLENGES_COLLECTION
from app.services import achievement_service, tmdb_service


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


def test_achievements_unlock_once_movie_tv_separation_and_notification_dedup(db_app, monkeypatch):
    client = db_app.test_client()
    user, csrf = _login_user(
        client, monkeypatch, sub="ach-1", email="ach1@example.com", name="Alex", username="ach_alex"
    )
    uid = user["id"]

    with db_app.app_context():
        upsert_movie_feature(
            27205,
            "movie",
            feature_data={
                "title": "Inception",
                "genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"}],
                "directors": [{"id": 525, "name": "Christopher Nolan"}],
                "cast": [{"id": 6193, "name": "Leonardo DiCaprio"}],
                "original_language": "en",
                "release_year": 2010,
            },
        )
        upsert_movie_feature(
            27205,
            "tv",
            feature_data={
                "title": "TV Same ID",
                "genres": [{"id": 53, "name": "Thriller"}],
                "directors": [{"id": 999, "name": "Director TV"}],
                "cast": [],
                "original_language": "ko",
                "release_year": 2022,
            },
        )
        # Seed unreleased movie
        future_date = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
        upsert_cache_entry(
            cache_key=tmdb_service.build_cache_key("/movie/999052", {"language": "en-US"}),
            endpoint="/movie/999052",
            query_params={"language": "en-US"},
            response_data={"id": 999052, "title": "Unreleased", "release_date": future_date, "status": "Planned"},
            ttl_seconds=3600,
        )

    # Watchlist addition must NOT unlock First Watch
    assert (
        client.put("/api/activity/movies/27205/watchlist", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )
    ach_before = client.get("/api/achievements").get_json()["data"]
    first_watch = next(a for a in ach_before["items"] if a["achievement_id"] == "first_watch")
    assert first_watch["unlocked"] is False

    # Unreleased movie cannot be watched or unlock achievements
    assert (
        client.put("/api/activity/movies/999052/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code
        == 400
    )

    # Watching TV show does NOT unlock movie-only First Watch
    assert (
        client.put("/api/activity/movies/27205/watched", json={"media_type": "tv"}, headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )
    ach_tv = client.get("/api/achievements").get_json()["data"]
    assert next(a for a in ach_tv["items"] if a["achievement_id"] == "first_watch")["unlocked"] is False

    # Watch movie -> unlocks First Watch, awards points once, sends 1 notification
    assert (
        client.put("/api/activity/movies/27205/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )
    ach_after = client.get("/api/achievements").get_json()["data"]
    fw_after = next(a for a in ach_after["items"] if a["achievement_id"] == "first_watch")
    assert fw_after["unlocked"] is True
    assert fw_after["points_awarded"] == 15
    assert ach_after["summary"]["total_points"] == 15

    # Reconcile multiple times -> points and notifications must NOT duplicate
    rec1 = client.post("/api/achievements/reconcile", headers={"X-CSRF-Token": csrf}).get_json()["data"]
    assert rec1["newly_unlocked"] == []
    assert rec1["summary"]["total_points"] == 15
    notifs = client.get("/api/notifications").get_json()["data"]["items"]
    ach_notifs = [n for n in notifs if n["notification_type"] == "achievement_unlocked"]
    assert len(ach_notifs) == 1

    # Removing watched status preserves already-unlocked achievement
    assert client.delete("/api/activity/movies/27205/watched?media_type=movie", headers={"X-CSRF-Token": csrf}).status_code == 200
    rec2 = client.post("/api/achievements/reconcile", headers={"X-CSRF-Token": csrf}).get_json()["data"]
    assert next(a for a in rec2["items"] if a["achievement_id"] == "first_watch")["unlocked"] is True

    # Publish review -> unlocks First Review
    assert (
        client.post(
            "/api/movies/27205/reviews",
            json={"media_type": "movie", "title": "Great", "body": "Loved it."},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 201
    )
    ach_rev = client.get("/api/achievements").get_json()["data"]
    assert next(a for a in ach_rev["items"] if a["achievement_id"] == "first_review")["unlocked"] is True

    # Concurrent-safe upsert check: re-evaluating same user returns newly_unlocked=[]
    with db_app.app_context():
        again = achievement_service.evaluate_user_achievements(uid)
        assert again["newly_unlocked"] == []


def test_monthly_challenges_join_progress_completion_and_expired_block(db_app, monkeypatch):
    client = db_app.test_client()
    _, csrf = _login_user(
        client, monkeypatch, sub="ch-1", email="ch1@example.com", name="Sam", username="ch_sam"
    )

    with db_app.app_context():
        for tid in (501, 502, 503):
            upsert_movie_feature(
                tid,
                "movie",
                feature_data={
                    "title": f"Thriller {tid}",
                    "genres": [{"id": 53, "name": "Thriller"}],
                    "directors": [{"id": 10, "name": "Dir"}],
                    "cast": [],
                    "original_language": "en",
                    "release_year": 2020,
                },
            )

    # List active monthly challenges & join thriller challenge
    ch_res = client.get("/api/challenges")
    assert ch_res.status_code == 200
    ch_data = ch_res.get_json()["data"]
    period_key = ch_data["period_key"]
    assert any(c["challenge_id"] == "monthly_genre_thriller" for c in ch_data["active_challenges"])

    join_res = client.post("/api/challenges/monthly_genre_thriller/join", headers={"X-CSRF-Token": csrf})
    assert join_res.status_code == 201
    assert join_res.get_json()["data"]["challenge"]["joined"] is True

    # Duplicate join blocked (409)
    assert client.post("/api/challenges/monthly_genre_thriller/join", headers={"X-CSRF-Token": csrf}).status_code == 409

    # Watch 3 Thriller movies (plus rewatch on 501 which must NOT double count when allow_rewatches=False)
    for tid in (501, 502):
        assert client.put(f"/api/activity/movies/{tid}/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.post("/api/activity/movies/501/rewatch", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code == 200

    mid_ch = client.get("/api/challenges").get_json()["data"]["active_challenges"]
    thriller_mid = next(c for c in mid_ch if c["challenge_id"] == "monthly_genre_thriller")
    assert thriller_mid["progress"] == 2
    assert thriller_mid["completed"] is False

    # Watch 3rd unique Thriller -> completes challenge & creates 1 notification
    assert client.put("/api/activity/movies/503/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf}).status_code == 200
    done_data = client.get("/api/challenges").get_json()["data"]
    thriller_done = next(c for c in done_data["active_challenges"] if c["challenge_id"] == "monthly_genre_thriller")
    assert thriller_done["completed"] is True
    assert thriller_done["points_awarded"] == 60
    assert len(done_data["completed_history"]) == 1

    notifs = client.get("/api/notifications").get_json()["data"]["items"]
    ch_notifs = [n for n in notifs if n["notification_type"] == "challenge_completed"]
    assert len(ch_notifs) == 1

    # Expired challenge cannot be joined (400)
    with db_app.app_context():
        from app.extensions import mongo
        db = mongo.get_db()
        db[MONTHLY_CHALLENGES_COLLECTION].update_one(
            {"challenge_id": "monthly_classic_decades", "period_key": period_key},
            {"$set": {"end_date": datetime.now(timezone.utc) - timedelta(days=1)}},
        )
    exp_res = client.post("/api/challenges/monthly_classic_decades/join", headers={"X-CSRF-Token": csrf})
    assert exp_res.status_code == 400


def test_friend_leaderboard_ranking_tiebreaking_and_privacy(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()
    client_c = db_app.test_client()

    user_a, csrf_a = _login_user(client_a, monkeypatch, sub="lb-a", email="lba@example.com", name="Alice", username="alice_lb")
    user_b, csrf_b = _login_user(client_b, monkeypatch, sub="lb-b", email="lbb@example.com", name="Bob", username="bob_lb")
    user_c, csrf_c = _login_user(client_c, monkeypatch, sub="lb-c", email="lbc@example.com", name="Private", username="priv_lb")

    # C is private
    assert client_c.patch("/api/users/privacy", json={"profile_visibility": "private"}, headers={"X-CSRF-Token": csrf_c}).status_code == 200

    # A follows B
    assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 201

    # B watches a movie -> earns First Watch (15 pts), A has 0 pts
    assert client_b.put("/api/activity/movies/27205/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf_b}).status_code == 200

    lb_res = client_a.get("/api/leaderboards?category=achievement_points&scope=all_time")
    assert lb_res.status_code == 200
    items = lb_res.get_json()["data"]["items"]
    assert [it["user"]["username"] for it in items] == ["bob_lb", "alice_lb"]
    assert items[0]["rank"] == 1
    assert items[0]["score"] == 15
    assert items[1]["rank"] == 2
    assert items[1]["score"] == 0

    # Private user achievements endpoint rejected for non-owner (403)
    assert client_a.get(f"/api/users/{user_c['id']}/achievements").status_code == 403


def test_phase_5_2_audit_edge_cases(db_app, monkeypatch):
    """Verify genre/director/language badges, anti-farming, monthly leaderboard scope, and challenge idempotency."""
    from app.models import USER_ACHIEVEMENTS_COLLECTION, ensure_monthly_challenges
    from app.extensions import mongo

    client_a = db_app.test_client()
    client_b = db_app.test_client()
    user_a, csrf_a = _login_user(client_a, monkeypatch, sub="aud-a", email="auda@example.com", name="AudA", username="aud_a")
    user_b, csrf_b = _login_user(client_b, monkeypatch, sub="aud-b", email="audb@example.com", name="AudB", username="aud_b")

    with db_app.app_context():
        # Seed 3 movies by the same director across 3 languages & 5 genres
        for tid, lang, genres in [
            (701, "en", [{"id": 28, "name": "Action"}, {"id": 12, "name": "Adventure"}]),
            (702, "ko", [{"id": 53, "name": "Thriller"}, {"id": 9648, "name": "Mystery"}]),
            (703, "fr", [{"id": 18, "name": "Drama"}]),
        ]:
            upsert_movie_feature(
                tid,
                "movie",
                feature_data={
                    "title": f"Auteur Film {tid}",
                    "genres": genres,
                    "directors": [{"id": 777, "name": "Auteur X"}],
                    "cast": [],
                    "original_language": lang,
                    "release_year": 2021,
                },
            )

        # Idempotent monthly challenge generation
        ensure_monthly_challenges()
        ensure_monthly_challenges()
        db = mongo.get_db()
        assert db["monthly_challenges"].count_documents({"challenge_id": "monthly_genre_thriller"}) == 1

    # Watch all 3 -> unlocks director_devotee (3 by Auteur X), genre_adventurer (5 genres), beyond_hollywood (3 languages)
    for tid in (701, 702, 703):
        assert client_a.put(f"/api/activity/movies/{tid}/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf_a}).status_code == 200

    ach_a = client_a.get("/api/achievements").get_json()["data"]["items"]
    ach_map = {a["achievement_id"]: a for a in ach_a}
    assert ach_map["director_devotee"]["unlocked"] is True
    assert ach_map["genre_adventurer"]["unlocked"] is True
    assert ach_map["beyond_hollywood"]["unlocked"] is True

    # Follow / unfollow / re-follow farming does not inflate following_count beyond 1
    for _ in range(2):
        assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 201
        assert client_a.delete(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 201
    ach_follow = client_a.get("/api/achievements").get_json()["data"]["items"]
    mc = next(a for a in ach_follow if a["achievement_id"] == "movie_companion")
    assert mc["progress"] == 1
    assert mc["unlocked"] is False

    # Review like / unlike / re-like farming does not inflate review_likes_received beyond 1
    rev = client_a.post(
        "/api/movies/701/reviews",
        json={"media_type": "movie", "title": "Solid", "body": "Great direction."},
        headers={"X-CSRF-Token": csrf_a},
    ).get_json()["data"]["review"]
    assert client_b.post(f"/api/reviews/{rev['id']}/like", headers={"X-CSRF-Token": csrf_b}).status_code == 200
    assert client_b.delete(f"/api/reviews/{rev['id']}/like", headers={"X-CSRF-Token": csrf_b}).status_code == 200
    assert client_b.post(f"/api/reviews/{rev['id']}/like", headers={"X-CSRF-Token": csrf_b}).status_code == 200
    ach_likes = client_a.get("/api/achievements").get_json()["data"]["items"]
    cv = next(a for a in ach_likes if a["achievement_id"] == "community_voice")
    assert cv["progress"] == 1

    # Monthly leaderboard excludes achievements unlocked in a previous month
    with db_app.app_context():
        db = mongo.get_db()
        db[USER_ACHIEVEMENTS_COLLECTION].update_many(
            {"unlocked": True},
            {"$set": {"unlocked_at": datetime.now(timezone.utc) - timedelta(days=45)}},
        )
    lb_monthly = client_a.get("/api/leaderboards?category=achievement_points&scope=monthly").get_json()["data"]["items"]
    assert all(row["score"] == 0 for row in lb_monthly)
    lb_all = client_a.get("/api/leaderboards?category=achievement_points&scope=all_time").get_json()["data"]["items"]
    assert any(row["score"] > 0 for row in lb_all)
