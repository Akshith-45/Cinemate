"""Tests for Phase 4.4: Social Feed, Notifications, AI Gist Providers, and People/TV Discovery."""

from __future__ import annotations

from unittest.mock import Mock

from app.models import upsert_cache_entry
from app.services import ai_gist_service, tmdb_service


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


def test_social_feed_and_notifications_lifecycle(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()
    client_c = db_app.test_client()

    user_a, csrf_a = _login_user(
        client_a, monkeypatch, sub="p44-a", email="p44a@example.com", name="Aarav", username="aarav44"
    )
    user_b, csrf_b = _login_user(
        client_b, monkeypatch, sub="p44-b", email="p44b@example.com", name="Diya", username="diya44"
    )
    user_c, csrf_c = _login_user(
        client_c, monkeypatch, sub="p44-c", email="p44c@example.com", name="Private", username="priv44"
    )

    with db_app.app_context():
        upsert_cache_entry(
            cache_key=tmdb_service.build_cache_key("/movie/27205", {"language": "en-US"}),
            endpoint="/movie/27205",
            query_params={"language": "en-US"},
            response_data={"id": 27205, "title": "Inception", "release_date": "2010-07-16", "genre_ids": [878]},
            ttl_seconds=3600,
        )

    # A follows B -> B gets 1 new_follower notification
    assert (
        client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code
        == 201
    )
    assert client_b.get("/api/notifications/unread-count").get_json()["data"]["unread_count"] == 1

    # B watches and reviews Inception
    assert (
        client_b.put(
            "/api/activity/movies/27205/watched",
            json={"media_type": "movie"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 200
    )
    rev_res = client_b.post(
        "/api/movies/27205/reviews",
        json={"media_type": "movie", "title": "Mind-bending", "body": "Classic Nolan."},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert rev_res.status_code == 201
    review_id = rev_res.get_json()["data"]["review"]["id"]

    # A likes and comments on B's review -> B receives notifications (no duplicates on repeat)
    assert client_a.post(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.post(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert (
        client_a.post(
            f"/api/reviews/{review_id}/comments",
            json={"body": "Agreed!"},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 201
    )

    # B marks one notification read, then marks all read
    notifs_b = client_b.get("/api/notifications").get_json()["data"]
    social_notifs = [
        n
        for n in notifs_b["items"]
        if n["notification_type"] in {"new_follower", "review_liked", "review_commented"}
    ]
    assert len(social_notifs) == 3
    initial_unread = notifs_b["unread_count"]
    first_notif_id = notifs_b["items"][0]["id"]
    # A cannot mark B's notification read (IDOR check -> 404)
    assert (
        client_a.patch(
            f"/api/notifications/{first_notif_id}/read", headers={"X-CSRF-Token": csrf_a}
        ).status_code
        == 404
    )
    mark_one = client_b.patch(
        f"/api/notifications/{first_notif_id}/read", headers={"X-CSRF-Token": csrf_b}
    )
    assert mark_one.status_code == 200
    assert mark_one.get_json()["data"]["unread_count"] == initial_unread - 1

    mark_all = client_b.post("/api/notifications/read-all", headers={"X-CSRF-Token": csrf_b})
    assert mark_all.status_code == 200
    assert mark_all.get_json()["data"]["unread_count"] == 0

    # A's feed includes B's watched + review, but NEVER A's own activity or C's activity
    feed_a = client_a.get("/api/feed?page=1&limit=10").get_json()["data"]
    types = [item["activity_type"] for item in feed_a["items"]]
    assert "watched" in types
    assert "review_published" in types
    assert all(item["actor"]["id"] == user_b["id"] for item in feed_a["items"])

    # If B switches profile to private, A's feed no longer exposes B's activity
    assert (
        client_b.patch(
            "/api/users/privacy",
            json={"profile_visibility": "private"},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 200
    )
    feed_after_priv = client_a.get("/api/feed").get_json()["data"]
    assert feed_after_priv["items"] == []

    # C (unfollowed) has empty feed
    assert client_c.get("/api/feed").get_json()["data"]["items"] == []


def test_ai_gist_gemini_primary_groq_fallback_and_local_fallback(db_app, monkeypatch):
    evidence = {
        "insufficient_activity": False,
        "confidence": 0.8,
        "watched_count": 12,
        "top_genres": [{"name": "Science Fiction", "count": 5}, {"name": "Thriller", "count": 4}],
        "top_directors": [{"name": "Christopher Nolan", "count": 3}],
        "top_actors": [{"name": "Cillian Murphy", "count": 3}],
        "verdict_breakdown": {"masterpiece": 4},
        "mainstream_ratio": 0.6,
    }

    with db_app.app_context():
        db_app.config["GEMINI_API_KEY"] = "fake-gemini"
        db_app.config["GROQ_API_KEY"] = "fake-groq"
        db_app.config["PRIMARY_AI_PROVIDER"] = "gemini"
        db_app.config["FALLBACK_AI_PROVIDER"] = "groq"

        # 1. Gemini fails -> Groq succeeds
        def fake_post(url, **kwargs):
            resp = Mock()
            if "generativelanguage.googleapis.com" in url:
                resp.raise_for_status.side_effect = RuntimeError("429 Quota exceeded")
                return resp
            resp.raise_for_status.return_value = None
            resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": '{"title":"The Midnight Theorist","allegations":["Pauses trailers frame by frame.","Rewatches Inception at 2 AM.","Trusts plot twists over sleep."],"punchline":"Sleep is temporary, cinema is permanent."}'
                        }
                    }
                ]
            }
            return resp

        monkeypatch.setattr("app.services.ai_gist_service.requests.post", fake_post)
        res = ai_gist_service.generate_gist_from_evidence(evidence)
        assert res["title"] == "The Midnight Theorist"
        assert res["provider_used"] == "groq"

        # 2. Both fail -> local fallback succeeds
        def fake_post_both_fail(url, **kwargs):
            raise RuntimeError("Upstream down")

        monkeypatch.setattr("app.services.ai_gist_service.requests.post", fake_post_both_fail)
        fallback_res = ai_gist_service.generate_gist_from_evidence(evidence)
        assert fallback_res["title"]
        assert fallback_res["provider_used"] == "evidence_fallback"
        assert fallback_res["provider_status"] == "fallback"
        assert len(fallback_res["allegations"]) >= 3


def test_people_and_tv_discover_endpoints(db_app, monkeypatch):
    client = db_app.test_client()

    def fake_get_person(pid, *, language="en-US"):
        return {
            "id": 525,
            "name": "Christopher Nolan",
            "known_for_department": "Directing",
            "biography": "British-American filmmaker.",
            "combined_credits": {
                "cast": [{"id": 1, "media_type": "movie", "title": "Cameo", "popularity": 5.0}],
                "crew": [
                    {"id": 27205, "media_type": "movie", "title": "Inception", "job": "Director", "department": "Directing", "popularity": 95.0},
                    {"id": 157336, "media_type": "movie", "title": "Interstellar", "job": "Writer", "department": "Writing", "popularity": 90.0},
                ],
            },
        }

    monkeypatch.setattr("app.services.tmdb_service.get_person_details", fake_get_person)
    monkeypatch.setattr(
        "app.services.tmdb_service.discover_tv",
        lambda **kwargs: {"page": 1, "results": [{"id": 70523, "name": "Dark"}], "total_pages": 1},
    )

    person_res = client.get("/api/people/525")
    assert person_res.status_code == 200
    pdata = person_res.get_json()["data"]
    assert pdata["name"] == "Christopher Nolan"
    # Only job == Director & department == Directing is in directing_credits (Writer excluded)
    assert [c["title"] for c in pdata["directing_credits"]] == ["Inception"]
    assert [c["title"] for c in pdata["acting_credits"]] == ["Cameo"]

    tv_disc = client.get("/api/tv/discover?genre_ids=10765&page=1")
    assert tv_disc.status_code == 200
    assert tv_disc.get_json()["data"]["results"][0]["name"] == "Dark"
