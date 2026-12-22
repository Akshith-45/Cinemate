"""Tests for Phase 5.4: Advanced AI Management, Admin Dashboard APIs, Moderation & Audit Logs."""

from __future__ import annotations

import json

import requests
from bson import ObjectId

from app.extensions import mongo
from app.models import USER_COLLECTION, create_review, upsert_movie_feature
from app.services import ai_gist_service, ai_provider_service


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
    csrf = login_res.get_json()["data"]["csrf_token"]
    u_res = client.patch(
        "/api/users/username",
        json={"username": username},
        headers={"X-CSRF-Token": csrf},
    )
    assert u_res.status_code == 200
    return u_res.get_json()["data"]["user"], csrf


def test_admin_rbac_user_suspension_moderation_and_audit_logs(db_app, monkeypatch):
    client_admin = db_app.test_client()
    client_user = db_app.test_client()

    admin, csrf_admin = _login_user(
        client_admin, monkeypatch, sub="p54-adm", email="p54adm@example.com", name="Admin", username="p54_admin"
    )
    user, csrf_user = _login_user(
        client_user, monkeypatch, sub="p54-usr", email="p54usr@example.com", name="User", username="p54_user"
    )
    with db_app.app_context():
        mongo.get_db()[USER_COLLECTION].update_one({"_id": ObjectId(admin["id"])}, {"$set": {"role": "admin"}})

    # Unauthenticated and ordinary-user requests to /api/admin/* are rejected
    anon = db_app.test_client()
    assert anon.get("/api/admin/overview").status_code == 401
    assert client_user.get("/api/admin/overview").status_code == 403
    assert client_user.get("/api/admin/users").status_code == 403
    assert client_user.get("/api/admin/ai").status_code == 403
    assert client_user.get("/api/admin/audit-logs").status_code == 403
    assert (
        client_user.post(
            f"/api/admin/users/{user['id']}/suspend",
            json={"reason": "test", "confirm": True},
            headers={"X-CSRF-Token": csrf_user},
        ).status_code
        == 403
    )

    # Admin overview & user search succeed
    ov = client_admin.get("/api/admin/overview")
    assert ov.status_code == 200
    ov_data = ov.get_json()["data"]["overview"]
    assert ov_data["users"]["total"] >= 2
    assert ov_data["ratings"]["total"] == 0
    assert ov_data["ratings"]["average"] is None
    assert ov_data["ratings"]["most_rated_movies"] == []

    # Seed CineMate user ratings, reviews (active + removed), and TMDB vote_average (which must NOT be used)
    with db_app.app_context():
        upsert_movie_feature(
            299534,
            "movie",
            feature_data={"title": "Avengers: Endgame", "release_date": "2019-04-24", "vote_average": 9.9},
        )
        from app.models import USER_MOVIE_STATES_COLLECTION, REVIEWS_COLLECTION
        mongo.get_db()[USER_MOVIE_STATES_COLLECTION].insert_many([
            {"user_id": ObjectId(user["id"]), "media_type": "movie", "tmdb_id": 299534, "watched": True, "rating": 8.0},
            {"user_id": ObjectId(admin["id"]), "media_type": "movie", "tmdb_id": 299534, "watched": True, "rating": 9.0},
        ])
        mongo.get_db()[REVIEWS_COLLECTION].insert_many([
            # Same user/movie as state above -> deduplicated, updates rating to 8.0
            {"user_id": ObjectId(user["id"]), "media_type": "movie", "tmdb_id": 299534, "status": "active", "rating": 8.0, "movie_title": "Avengers: Endgame"},
            # Removed review -> MUST NOT count
            {"user_id": ObjectId(), "media_type": "movie", "tmdb_id": 299534, "status": "removed", "rating": 1.0, "movie_title": "Avengers: Endgame"},
        ])

    ov2 = client_admin.get("/api/admin/overview")
    assert ov2.status_code == 200
    r_stats = ov2.get_json()["data"]["overview"]["ratings"]
    assert r_stats["total"] == 2
    assert r_stats["average"] == 8.5
    assert r_stats["most_rated_movies"][0]["tmdb_id"] == 299534
    assert r_stats["most_rated_movies"][0]["rating_count"] == 2
    assert r_stats["most_rated_movies"][0]["average_rating"] == 8.5

    users_res = client_admin.get("/api/admin/users?search=p54_user")
    assert users_res.status_code == 200
    assert users_res.get_json()["data"]["items"][0]["id"] == user["id"]

    # Suspension requires explicit confirmation; cannot suspend self
    assert (
        client_admin.post(
            f"/api/admin/users/{user['id']}/suspend",
            json={"reason": "Spamming", "confirm": False},
            headers={"X-CSRF-Token": csrf_admin},
        ).status_code
        == 400
    )
    assert (
        client_admin.post(
            f"/api/admin/users/{admin['id']}/suspend",
            json={"reason": "Self", "confirm": True},
            headers={"X-CSRF-Token": csrf_admin},
        ).status_code
        == 403
    )

    # Suspend user -> session immediately invalidated -> restore user
    susp = client_admin.post(
        f"/api/admin/users/{user['id']}/suspend",
        json={"reason": "Repeated abuse", "confirm": True},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert susp.status_code == 200
    assert susp.get_json()["data"]["user"]["account_status"] == "suspended"
    assert client_user.get("/api/auth/me").status_code == 401

    rest = client_admin.post(
        f"/api/admin/users/{user['id']}/restore",
        json={"confirm": True, "reason": "Appeal accepted"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert rest.status_code == 200
    assert rest.get_json()["data"]["user"]["account_status"] == "active"

    # Re-login user to submit a review and report it
    user2, csrf_user2 = _login_user(
        client_user, monkeypatch, sub="p54-usr", email="p54usr@example.com", name="User", username="p54_user"
    )
    with db_app.app_context():
        upsert_movie_feature(27205, "movie", feature_data={"title": "Inception"})
        rev = create_review(
            user_id=ObjectId(user2["id"]),
            tmdb_id=27205,
            media_type="movie",
            title="Bad review",
            body="Inappropriate spam content here.",
            verdict_id="skip",
        )
        rev_id = rev["id"]

    rep = client_user.post(
        "/api/reports",
        json={"target_type": "review", "target_id": rev_id, "reason": "Spam review"},
        headers={"X-CSRF-Token": csrf_user2},
    )
    assert rep.status_code == 201
    report_id = rep.get_json()["data"]["report"]["id"]

    # Duplicate open report by same user for same target rejected (409)
    dup_rep = client_user.post(
        "/api/reports",
        json={"target_type": "review", "target_id": rev_id, "reason": "Spam again"},
        headers={"X-CSRF-Token": csrf_user2},
    )
    assert dup_rep.status_code == 409

    res_rep = client_admin.post(
        f"/api/admin/moderation/reports/{report_id}/resolve",
        json={"action": "remove_content", "reason": "Confirmed spam"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert res_rep.status_code == 200
    assert res_rep.get_json()["data"]["report"]["status"] == "resolved"

    # Audit logs recorded user_suspended, user_restored, review_removed, report_resolved
    aud = client_admin.get("/api/admin/audit-logs")
    assert aud.status_code == 200
    actions = {item["action"] for item in aud.get_json()["data"]["items"]}
    assert {"user_suspended", "user_restored", "review_removed", "report_resolved"}.issubset(actions)


def test_ai_provider_management_fallback_cooldown_and_no_secret_leak(db_app, monkeypatch):
    ai_provider_service.reset_ai_metrics()
    client_admin = db_app.test_client()
    admin, csrf_admin = _login_user(
        client_admin, monkeypatch, sub="p54-ai", email="p54ai@example.com", name="AI Admin", username="p54_ai_admin"
    )
    with db_app.app_context():
        mongo.get_db()[USER_COLLECTION].update_one({"_id": ObjectId(admin["id"])}, {"$set": {"role": "admin"}})
        db_app.config["GEMINI_API_KEY"] = "secret-gemini-test-key"
        db_app.config["GROQ_API_KEY"] = "secret-groq-test-key"

    # Error categorization & cooldown tracking
    with db_app.app_context():
        assert ai_provider_service.categorize_ai_error(requests.Timeout("timed out")) == "timeout"
        ai_provider_service.record_provider_failure("gemini", RuntimeError("Quota exceeded"), task_type="gist")
        assert ai_provider_service.is_provider_in_cooldown("gemini") is True

        # Fallback tracking with Gist provider adapters
        res = ai_gist_service.generate_gist_from_evidence(
            {"insufficient_activity": False, "titles_engaged": 4, "watched_count": 4, "top_genres": [{"name": "Drama", "count": 4}], "mainstream_ratio": 0.5, "niche_ratio": 0.5},
            providers={
                "gemini": lambda ev, m: (_ for _ in ()).throw(requests.Timeout("timeout")),
                "groq": lambda ev, m: {
                    "title": "Groq Fallback Persona",
                    "allegations": ["Line 1", "Line 2", "Line 3"],
                    "punchline": "Groq punchline",
                },
            },
        )
        assert res["provider_used"] == "groq"

    # Update AI provider priority; invalid / self-fallback rejected (400)
    assert (
        client_admin.patch(
            "/api/admin/ai/config",
            json={"primary_provider": "invalid_ai", "fallback_provider": "groq"},
            headers={"X-CSRF-Token": csrf_admin},
        ).status_code
        == 400
    )
    assert (
        client_admin.patch(
            "/api/admin/ai/config",
            json={"primary_provider": "groq", "fallback_provider": "groq"},
            headers={"X-CSRF-Token": csrf_admin},
        ).status_code
        == 400
    )
    cfg = client_admin.patch(
        "/api/admin/ai/config",
        json={"primary_provider": "groq", "fallback_provider": "gemini"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert cfg.status_code == 200
    assert cfg.get_json()["data"]["ai_config"]["primary_provider"] == "groq"

    # Cooldown expiration and recovery
    from datetime import datetime, timedelta, timezone

    with ai_provider_service._metrics_lock:
        ai_provider_service._PROVIDER_METRICS["gemini"]["cooldown_until"] = datetime.now(timezone.utc) - timedelta(seconds=5)
    assert ai_provider_service.is_provider_in_cooldown("gemini") is False

    # Verify /api/admin/ai exposes health & task stats but NEVER exposes API keys
    ai_res = client_admin.get("/api/admin/ai")
    assert ai_res.status_code == 200
    raw_text = json.dumps(ai_res.get_json())
    assert "secret-gemini-test-key" not in raw_text
    assert "secret-groq-test-key" not in raw_text
    ai_data = ai_res.get_json()["data"]["ai"]
    assert ai_data["tasks"]["fallback_count"] >= 1
    assert ai_data["providers"]["gemini"]["error_counts"]["quota"] >= 1
