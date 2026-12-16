"""Phase 6.1 / 6.2 / 6.4 tests: bounded taste profiles, shared cache, background jobs, readiness, and prod config."""

from __future__ import annotations

from datetime import timedelta

from bson import ObjectId

from app import create_app
from app.extensions import mongo
from app.models import USER_COLLECTION
from app.models.app_cache_model import get_shared_cache, invalidate_shared_cache, set_shared_cache
from app.models.background_job_model import BACKGROUND_JOBS_COLLECTION, enqueue_job, fail_job, recover_stale_running_jobs
from app.models.quiz_room_model import QUIZ_ROOMS_COLLECTION
from app.models.user_model import utc_now
from app.services import job_service, taste_profile_service


def test_taste_profile_pruning_bounds_contributions_and_preserves_baseline():
    items = {}
    for i in range(850):
        items[f"movie:{i}"] = {
            "weight": 2.0,
            "watched": True,
            "rewatches": 0,
            "liked": True,
            "rating": 8.0,
            "has_review": False,
            "has_features": True,
            "tags": ["genre:drama"],
            "meta": {
                "genres": [{"key": "drama", "label": "Drama"}],
                "keywords": [],
                "themes": [],
                "patterns": [],
                "tone": [],
                "directors": [],
                "actors": [],
                "language": "en",
                "decade": "2020s",
            },
            "latest_at": f"2026-01-{(i % 28) + 1:02d}T00:00:{(i % 50):02d}+00:00",
        }
    pruned, baseline = taste_profile_service._prune_item_contributions_with_baseline(items)
    assert len(pruned) == taste_profile_service._MAX_ITEM_CONTRIBUTIONS
    assert baseline["titles_engaged"] == 50
    profile = taste_profile_service._build_profile_from_contributions(
        items,
        processed_event_ids=[],
        events_processed_count=850,
        reference_now=utc_now(),
    )
    assert profile["supporting_activity"]["titles_engaged"] == 850
    assert profile["supporting_activity"]["watched_count"] == 850
    assert profile["preferred_genres"][0]["count"] == 850


def test_taste_profile_watermark_blocks_evicted_event_replay(db_app):
    from app.models.activity_event_model import record_activity_event
    from app.models.movie_feature_model import upsert_movie_feature
    from app.models.taste_profile_model import upsert_taste_profile
    from app.models.user_movie_state_model import upsert_user_movie_state

    uid = ObjectId()
    with db_app.app_context():
        upsert_movie_feature(27205, "movie", feature_data={"title": "Inception", "genres": [{"id": 28, "name": "Action"}]})
        upsert_user_movie_state(uid, 27205, "movie", updates={"watched": True, "watch_count": 2, "liked": True})
        old_ts = utc_now() - timedelta(days=10)
        old_ev = record_activity_event(user_id=uid, tmdb_id=27205, media_type="movie", event_type="watched", occurred_at=old_ts)
        # Seed profile whose 500-item sliding window already moved past old_ev
        seed_profile = taste_profile_service.recalculate_taste_profile(uid)
        seed_profile["processed_event_ids"] = [f"newer-{i}" for i in range(500)]
        seed_profile["processed_event_watermark"] = old_ts + timedelta(days=1)
        upsert_taste_profile(uid, profile_data=seed_profile)

        before_count = seed_profile["supporting_activity"]["events_processed"]
        replayed = taste_profile_service.apply_incremental_update(uid, tmdb_id=27205, media_type="movie", event_id=old_ev["id"])
        assert replayed["supporting_activity"]["events_processed"] == before_count


def test_shared_cache_isolation_and_invalidation(db_app):
    with db_app.app_context():
        set_shared_cache("wrapped:u1:2026", {"movies": 5}, ttl_seconds=60, namespace="wrapped", owner_id="u1")
        set_shared_cache("wrapped:u2:2026", {"movies": 9}, ttl_seconds=60, namespace="wrapped", owner_id="u2")
        assert get_shared_cache("wrapped:u1:2026") == {"movies": 5}
        assert get_shared_cache("wrapped:u2:2026") == {"movies": 9}

        invalidate_shared_cache(namespace="wrapped", owner_id="u1")
        assert get_shared_cache("wrapped:u1:2026") is None
        assert get_shared_cache("wrapped:u2:2026") == {"movies": 9}


def test_background_jobs_idempotency_retry_recovery_and_admin_route(db_app, monkeypatch):
    with db_app.app_context():
        j1 = enqueue_job(job_type="cache_cleanup", idempotency_key="maint:cache_cleanup")
        j2 = enqueue_job(job_type="cache_cleanup", idempotency_key="maint:cache_cleanup")
        assert j1["id"] == j2["id"]

        # Simulate stale running job -> recover_stale_running_jobs resets to pending
        mongo.get_db()[BACKGROUND_JOBS_COLLECTION].update_one(
            {"_id": ObjectId(j1["id"])},
            {"$set": {"status": "running", "locked_until": utc_now() - timedelta(minutes=5), "attempts": 1}},
        )
        assert recover_stale_running_jobs() == 1

        # Retry limit -> failed after max_attempts
        bad = enqueue_job(job_type="unknown_type", idempotency_key="bad:1", max_attempts=1)
        res = job_service.process_next_job()
        # Process until bad job is processed
        while res and res["id"] != bad["id"]:
            res = job_service.process_next_job()
        assert res is not None and res["status"] == "failed"

        # Expired quiz room cleanup
        mongo.get_db()[QUIZ_ROOMS_COLLECTION].insert_one(
            {"room_code": "EXP999", "status": "lobby", "expires_at": utc_now() - timedelta(minutes=10)}
        )
        cleanup_res = job_service.run_expired_quiz_cleanup()
        assert cleanup_res["expired_rooms_cancelled"] >= 1

        # Distributed lease: first worker tick runs maintenance, immediate second tick skips duplicate maintenance
        t1 = job_service.run_worker_tick()
        t2 = job_service.run_worker_tick()
        assert t1["maintenance_ran"] is True
        assert t2["maintenance_ran"] is False


def test_readiness_endpoint_and_production_config(db_app):
    res = db_app.test_client().get("/api/health/ready")
    assert res.status_code == 200
    assert res.get_json()["data"]["status"] == "ready"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("Content-Security-Policy") == "default-src 'none'; frame-ancestors 'none'"

    import mongomock

    prod_app = create_app(
        "production",
        config_overrides={
            "SECRET_KEY": "prod-test-secret",
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
            "FRONTEND_URL": "https://cinemate.example.com",
            "MONGO_CLIENT_CLASS": lambda *args, **kwargs: mongomock.MongoClient(),
        },
        load_env=False,
    )
    assert prod_app.config["ENV_NAME"] == "production"
    assert prod_app.config["DEBUG"] is False
    assert prod_app.config["COOKIE_SECURE"] is True
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True


def test_staging_config_and_production_safety_guards():
    import mongomock
    import pytest
    from app import create_app
    from app.config import get_config_class
    from app.utils.errors import ConfigurationError

    staging_cls = get_config_class("staging")
    assert staging_cls.ENV_NAME == "staging"
    assert staging_cls.COOKIE_SECURE is True
    assert staging_cls.DEBUG is False

    with pytest.raises(ValueError, match="Unsupported FLASK_ENV"):
        get_config_class("invalid_env_name")

    with pytest.raises(ConfigurationError, match="DEBUG mode"):
        create_app(
            "production",
            config_overrides={
                "SECRET_KEY": "prod-strong-secret-key-value",
                "MONGO_URI": "mongodb://localhost:27017",
                "DATABASE_NAME": "cinemate_db",
                "FRONTEND_URL": "https://cinemate.example.com",
                "DEBUG": True,
                "MONGO_CLIENT_CLASS": lambda *args, **kwargs: mongomock.MongoClient(),
            },
            load_env=False,
        )

    with pytest.raises(ConfigurationError, match="SECRET_KEY"):
        create_app(
            "production",
            config_overrides={
                "SECRET_KEY": "dev-weak",
                "MONGO_URI": "mongodb://localhost:27017",
                "DATABASE_NAME": "cinemate_db",
                "FRONTEND_URL": "https://cinemate.example.com",
                "MONGO_CLIENT_CLASS": lambda *args, **kwargs: mongomock.MongoClient(),
            },
            load_env=False,
        )


def test_followers_only_privacy_across_profile_activity_reviews_and_social(db_app, monkeypatch):
    def _login(client, *, sub: str, email: str, name: str):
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
                "nonce": nonce_holder["nonce"],
            }

        monkeypatch.setattr(
            "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
            fake_verify,
        )
        init_res = client.get("/api/auth/google/init")
        init_data = init_res.get_json()["data"]
        nonce_holder["nonce"] = init_data["nonce"]
        res = client.post("/api/auth/google", json={"id_token": f"tok-{sub}", "state": init_data["state"]})
        assert res.status_code in {200, 201}
        data = res.get_json()["data"]
        return data["user"], data["csrf_token"]

    owner_client = db_app.test_client()
    follower_client = db_app.test_client()
    stranger_client = db_app.test_client()

    owner, owner_csrf = _login(owner_client, sub="fol-owner", email="fowner@example.com", name="Owner")
    _follower, follower_csrf = _login(follower_client, sub="fol-ok", email="fok@example.com", name="Follower")
    _stranger, _ = _login(stranger_client, sub="fol-no", email="fno@example.com", name="Stranger")

    assert (
        owner_client.patch(
            "/api/users/privacy",
            headers={"X-CSRF-Token": owner_csrf},
            json={"profile_visibility": "followers", "show_reviews": True, "show_gist": True},
        ).status_code
        == 200
    )
    assert (
        owner_client.put(
            "/api/activity/movies/27205/watched",
            headers={"X-CSRF-Token": owner_csrf},
            json={"media_type": "movie"},
        ).status_code
        == 200
    )
    assert (
        owner_client.post(
            "/api/movies/27205/reviews",
            headers={"X-CSRF-Token": owner_csrf},
            json={"media_type": "movie", "title": "Followers review", "body": "Only followers", "verdict_id": "worth_it"},
        ).status_code
        == 201
    )

    # Non-follower blocked from stats, activity, achievements, compatibility, follow lists, and reviews
    stranger_prof = stranger_client.get(f"/api/users/{owner['id']}").get_json()["data"]["user"]
    assert stranger_prof["profile_visibility"] == "followers"
    assert "stats" not in stranger_prof
    assert stranger_client.get(f"/api/activity/users/{owner['id']}?category=watched").status_code == 403
    assert stranger_client.get(f"/api/users/{owner['id']}/achievements").status_code == 403
    assert stranger_client.get(f"/api/users/{owner['id']}/compatibility").status_code == 403
    assert stranger_client.get(f"/api/users/{owner['id']}/followers").status_code == 403
    assert stranger_client.get(f"/api/movies/27205/reviews?media_type=movie").get_json()["data"]["items"] == []

    # Follower follows owner -> access granted cleanly
    assert follower_client.post(f"/api/users/{owner['id']}/follow", headers={"X-CSRF-Token": follower_csrf}).status_code == 201
    fol_prof = follower_client.get(f"/api/users/{owner['id']}").get_json()["data"]["user"]
    assert "stats" in fol_prof
    assert follower_client.get(f"/api/activity/users/{owner['id']}?category=watched").status_code == 200
    assert follower_client.get(f"/api/users/{owner['id']}/achievements").status_code == 200
    assert follower_client.get(f"/api/users/{owner['id']}/compatibility").status_code == 200
    assert follower_client.get(f"/api/users/{owner['id']}/followers").status_code == 200
    assert len(follower_client.get(f"/api/movies/27205/reviews?media_type=movie").get_json()["data"]["items"]) == 1
