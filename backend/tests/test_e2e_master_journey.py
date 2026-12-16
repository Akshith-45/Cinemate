"""End-to-end backend API journey across two user accounts and admin moderation (Section 6)."""

from __future__ import annotations

from bson import ObjectId

from app.extensions import mongo
from app.models import USER_COLLECTION, upsert_movie_feature


def _login_account(client, monkeypatch, *, sub: str, email: str, name: str, username: str):
    nonce_holder = {"nonce": ""}

    def fake_verify(token, req, audience):
        return {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "",
            "nonce": token_nonce_holder["nonce"] if "token_nonce_holder" in locals() else nonce_holder["nonce"],
        }

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify,
    )
    init_res = client.get("/api/auth/google/init")
    assert init_res.status_code == 200
    init_data = init_res.get_json()["data"]
    nonce_holder["nonce"] = init_data["nonce"]
    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"e2e-{sub}", "state": init_data["state"]},
    )
    assert login_res.status_code in {200, 201}
    csrf = login_res.get_json()["data"]["csrf_token"]
    u_res = client.patch(
        "/api/users/username",
        json={"username": username},
        headers={"X-CSRF-Token": csrf},
    )
    assert u_res.status_code == 200
    return u_res.get_json()["data"]["user"], csrf


def test_complete_two_account_and_admin_e2e_journey(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()
    client_admin = db_app.test_client()

    user_a, csrf_a = _login_account(
        client_a, monkeypatch, sub="e2e-a", email="e2ea@example.com", name="Alice Cine", username="alice_e2e"
    )
    user_b, csrf_b = _login_account(
        client_b, monkeypatch, sub="e2e-b", email="e2eb@example.com", name="Bob Cine", username="bob_e2e"
    )
    admin_u, csrf_admin = _login_account(
        client_admin, monkeypatch, sub="e2e-adm", email="e2eadm@example.com", name="Mod Admin", username="admin_e2e"
    )

    with db_app.app_context():
        mongo.get_db()[USER_COLLECTION].update_one(
            {"_id": ObjectId(admin_u["id"])},
            {"$set": {"role": "admin"}},
        )
        upsert_movie_feature(
            27205,
            "movie",
            feature_data={
                "title": "Inception",
                "release_year": 2010,
                "original_language": "en",
                "popularity": 120.0,
                "vote_average": 8.4,
                "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 28, "name": "Action"}],
                "themes": ["subconscious"],
                "directors": [{"id": 525, "name": "Christopher Nolan"}],
                "cast": [{"id": 6193, "name": "Leonardo DiCaprio", "character": "Dom Cobb"}],
                "normalized_tags": ["genre:science_fiction", "genre:action", "person:525", "lang:en", "decade:2010s"],
            },
        )
        upsert_movie_feature(
            157336,
            "movie",
            feature_data={
                "title": "Interstellar",
                "release_year": 2014,
                "original_language": "en",
                "popularity": 115.0,
                "vote_average": 8.4,
                "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}],
                "themes": ["space_exploration"],
                "directors": [{"id": 525, "name": "Christopher Nolan"}],
                "cast": [{"id": 10297, "name": "Matthew McConaughey"}],
                "normalized_tags": ["genre:science_fiction", "genre:drama", "person:525", "lang:en", "decade:2010s"],
            },
        )

    # Stub TMDB detail calls for watched/collection snapshots cleanly
    monkeypatch.setattr(
        "app.services.tmdb_service.get_movie_details",
        lambda tid, **kwargs: {
            "id": int(tid),
            "title": "Inception" if int(tid) == 27205 else "Interstellar",
            "release_date": "2010-07-16" if int(tid) == 27205 else "2014-11-07",
            "status": "Released",
            "poster_path": "/poster.jpg",
            "genres": [{"id": 878, "name": "Science Fiction"}],
        },
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.get_tv_details",
        lambda tid, **kwargs: {
            "id": int(tid),
            "name": "Dark",
            "first_air_date": "2017-12-01",
            "status": "Ended",
            "poster_path": "/dark.jpg",
            "genres": [{"id": 9648, "name": "Mystery"}],
        },
    )

    # 1. Account A updates profile, watches + rewatches + rates + reviews + generates Gist
    assert (
        client_a.put(
            f"/api/users/{user_a['id']}/profile",
            json={"display_name": "Alice Updated", "bio": "Sci-fi enthusiast"},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 200
    )
    assert client_a.put("/api/activity/movies/27205/watched", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.post("/api/activity/movies/27205/rewatch", json={"media_type": "movie"}, headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.put("/api/activity/movies/27205/rating", json={"media_type": "movie", "rating": 9.0}, headers={"X-CSRF-Token": csrf_a}).status_code == 200
    rev_res = client_a.post(
        "/api/movies/27205/reviews",
        json={"media_type": "movie", "title": "Mind-bending classic", "body": "Nolan at peak craft.", "verdict_id": "masterpiece"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert rev_res.status_code == 201
    review_id = rev_res.get_json()["data"]["review"]["id"]

    # Recommendations, Gist, Wrapped, Achievements & Challenges work
    assert client_a.get("/api/recommendations").status_code == 200
    assert client_a.get("/api/gist").status_code == 200
    assert client_a.get("/api/wrapped").status_code == 200
    assert client_a.get("/api/achievements").status_code == 200
    ch_res = client_a.get("/api/challenges")
    assert ch_res.status_code == 200

    # 2. Account A creates public and private collections (movie + TV sharing TMDB ID 27205)
    pub_col_res = client_a.post(
        "/api/collections",
        json={"title": "Sci-Fi Staples", "description": "Public list", "visibility": "public"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert pub_col_res.status_code == 201
    pub_col_id = pub_col_res.get_json()["data"]["collection"]["id"]

    priv_col_res = client_a.post(
        "/api/collections",
        json={"title": "Secret Picks", "description": "Private list", "visibility": "private"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert priv_col_res.status_code == 201
    priv_col_id = priv_col_res.get_json()["data"]["collection"]["id"]

    assert client_a.post(f"/api/collections/{pub_col_id}/items", json={"tmdb_id": 27205, "media_type": "movie"}, headers={"X-CSRF-Token": csrf_a}).status_code == 201
    assert client_a.post(f"/api/collections/{pub_col_id}/items", json={"tmdb_id": 27205, "media_type": "tv"}, headers={"X-CSRF-Token": csrf_a}).status_code == 201

    # Account B accesses public collection (200) and is blocked from private collection (403)
    b_pub = client_b.get(f"/api/collections/{pub_col_id}")
    assert b_pub.status_code == 200
    assert len(b_pub.get_json()["data"]["collection"]["items"]) == 2
    assert client_b.get(f"/api/collections/{priv_col_id}").status_code == 403

    # 3. Account A follows Account B -> Account B receives notification & B sees A's activity on feed
    assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 201
    b_notifs = client_b.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "new_follower" for n in b_notifs)
    assert client_b.post(f"/api/users/{user_a['id']}/follow", headers={"X-CSRF-Token": csrf_b}).status_code == 201
    feed_res = client_b.get("/api/feed")
    assert feed_res.status_code == 200
    assert len(feed_res.get_json()["data"]["items"]) >= 1

    # 4. Movie Battle: Account A creates room, Account B joins by room_code, both play & save match history
    room_res = client_a.post(
        "/api/quizzes",
        json={
            "selected_movies": [{"tmdb_id": 27205, "media_type": "movie", "title": "Inception", "release_year": 2010}],
            "question_count": 3,
            "round_duration_seconds": 30,
            "difficulty": "mixed",
            "invited_user_ids": [user_b["id"]],
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert room_res.status_code == 201
    room = room_res.get_json()["data"]["room"]
    room_id = room["id"]

    join_res = client_b.post("/api/quizzes/join-by-code", json={"room_code": room["room_code"]}, headers={"X-CSRF-Token": csrf_b})
    assert join_res.status_code == 200
    start_res = client_a.post(f"/api/quizzes/{room_id}/start", headers={"X-CSRF-Token": csrf_a})
    assert start_res.status_code == 200

    # Complete all rounds via both players
    state = start_res.get_json()["data"]["room"]
    for _rnd in range(int(state.get("question_count", 3)) + 2):
        if state["status"] != "active":
            break
        q = state["current_question"]
        assert "correct_index" not in q  # Anti-cheat during active round
        assert client_a.post(f"/api/quizzes/{room_id}/answer", json={"round_index": q["round_index"], "selected_index": 0}, headers={"X-CSRF-Token": csrf_a}).status_code == 200
        b_ans = client_b.post(f"/api/quizzes/{room_id}/answer", json={"round_index": q["round_index"], "selected_index": 1}, headers={"X-CSRF-Token": csrf_b})
        assert b_ans.status_code == 200
        state = b_ans.get_json()["data"]["room"]
        if state["status"] == "active":
            adv = client_a.post(f"/api/quizzes/{room_id}/next-round", headers={"X-CSRF-Token": csrf_a})
            assert adv.status_code == 200
            state = adv.get_json()["data"]["room"]

    assert state["status"] == "completed"
    hist_a = client_a.get("/api/quizzes/history").get_json()["data"]["items"]
    hist_b = client_b.get("/api/quizzes/history").get_json()["data"]["items"]
    assert any(m["room_id"] == room_id for m in hist_a)
    assert any(m["room_id"] == room_id for m in hist_b)

    # 5. Admin RBAC + Moderation + Audit log lifecycle
    assert client_b.get("/api/admin/overview").status_code == 403
    assert client_b.get("/api/admin/moderation/reports").status_code == 403

    rep_res = client_b.post(
        "/api/reports",
        json={"target_type": "review", "target_id": review_id, "reason": "Spam check", "details": "E2E audit report"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert rep_res.status_code == 201
    report_id = rep_res.get_json()["data"]["report"]["id"]

    adm_reports = client_admin.get("/api/admin/moderation/reports?status=open").get_json()["data"]["items"]
    assert any(r["id"] == report_id for r in adm_reports)

    res_mod = client_admin.post(
        f"/api/admin/moderation/reports/{report_id}/resolve",
        json={"action": "dismiss", "reason": "Verified false positive in E2E"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert res_mod.status_code == 200

    audit_items = client_admin.get("/api/admin/audit-logs").get_json()["data"]["items"]
    assert any(a["action"] == "report_dismissed" and a["target_id"] == report_id for a in audit_items)

    # 6. Logout cleanly invalidates session
    assert client_a.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.get("/api/auth/me").status_code == 401
