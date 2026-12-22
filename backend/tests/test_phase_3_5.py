"""Tests for Phase 3.5: Collaborative Filtering, Social Compatibility & Hybrid Recommendations."""

from __future__ import annotations

from bson import ObjectId

from app.extensions import mongo
from app.models import upsert_movie_feature, upsert_user_movie_state
from app.models.user_model import USER_COLLECTION, utc_now
from app.services import (
    collaborative_service,
    compatibility_service,
    preference_service,
    recommendation_feedback_service,
    recommendation_service,
    taste_profile_service,
)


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


def _seed_catalog() -> None:
    for tid, title, genres, themes, directors, cast, pop in (
        (
            27205,
            "Inception",
            [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            ["psychological"],
            [{"id": 525, "name": "Christopher Nolan"}],
            [{"id": 6193, "name": "Leonardo DiCaprio"}],
            120.0,
        ),
        (
            157336,
            "Interstellar",
            [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}],
            ["space_exploration"],
            [{"id": 525, "name": "Christopher Nolan"}],
            [{"id": 10297, "name": "Matthew McConaughey"}],
            130.0,
        ),
        (
            181808,
            "Coherence",
            [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            ["psychological"],
            [{"id": 90001, "name": "James Ward Byrkit"}],
            [{"id": 90002, "name": "Emily Baldoni"}],
            18.0,
        ),
        (
            1124,
            "The Prestige",
            [{"id": 18, "name": "Drama"}, {"id": 9648, "name": "Mystery"}],
            ["psychological"],
            [{"id": 525, "name": "Christopher Nolan"}],
            [{"id": 3894, "name": "Christian Bale"}],
            45.0,
        ),
    ):
        tags = [f"genre:{g['name'].lower().replace(' ', '_')}" for g in genres]
        tags.extend(f"theme:{t}" for t in themes)
        tags.extend(f"person:{d['id']}" for d in directors)
        tags.extend(f"person:{c['id']}" for c in cast)
        tags.extend(["lang:en", "decade:2010s"])
        upsert_movie_feature(
            tid,
            "movie",
            feature_data={
                "title": title,
                "release_year": 2013,
                "release_date": "2013-01-01",
                "original_language": "en",
                "popularity": pop,
                "vote_average": 8.1,
                "genres": genres,
                "themes": themes,
                "directors": directors,
                "cast": cast,
                "normalized_tags": tags,
            },
        )


def test_collaborative_filtering_similarity_exclusions_and_cold_start(db_app):
    with db_app.app_context():
        collaborative_service.clear_collaborative_cache()
        _seed_catalog()

        # Cold-start user with no interactions
        cold_uid = ObjectId()
        cold_cf = collaborative_service.get_collaborative_recommendations(cold_uid)
        assert cold_cf["collaborative_ready"] is False
        assert cold_cf["fallback_used"] is True
        assert cold_cf["items"] == []

        # Target user watched & loved Inception (27205) and Interstellar (157336)
        user_a = ObjectId()
        upsert_user_movie_state(
            user_a,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 2, "liked": True, "rating": 9.5},
        )
        upsert_user_movie_state(
            user_a,
            157336,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 9.0},
        )

        # Similar user B also loved Inception & Interstellar, and loved Coherence (181808) & The Prestige (1124)
        user_b = ObjectId()
        for tid, rating in ((27205, 9.0), (157336, 9.0), (181808, 9.5), (1124, 8.5)):
            upsert_user_movie_state(
                user_b,
                tid,
                "movie",
                updates={"watched": True, "watch_count": 1, "liked": True, "rating": rating},
            )

        # Dissimilar user C disliked Inception
        user_c = ObjectId()
        upsert_user_movie_state(
            user_c,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 2.0},
        )

        # User A marks The Prestige as not_interested -> must be excluded
        recommendation_feedback_service.submit_feedback(
            user_a, tmdb_id=1124, media_type="movie", feedback_type="not_interested"
        )

        cf_recs = collaborative_service.get_collaborative_recommendations(user_a, media_type="movie", use_cache=False)
        assert cf_recs["collaborative_ready"] is True
        assert cf_recs["neighbor_count"] >= 1
        rec_ids = [i["tmdb_id"] for i in cf_recs["items"]]
        # Already watched (27205, 157336) and not_interested (1124) are excluded; Coherence (181808) is discovered
        assert 27205 not in rec_ids
        assert 157336 not in rec_ids
        assert 1124 not in rec_ids
        assert rec_ids == [181808]
        assert "similar" in cf_recs["items"][0]["explanation"].lower()


def test_hybrid_recommendations_blend_and_cold_start_fallback(db_app):
    with db_app.app_context():
        collaborative_service.clear_collaborative_cache()
        _seed_catalog()

        # Cold-start user falls back cleanly to content-based mode
        cold_uid = ObjectId()
        preference_service.create_or_replace_preferences(
            cold_uid,
            {"genres": {"positive": ["Science Fiction"]}},
        )
        cold_hybrid = recommendation_service.get_hybrid_recommendations(cold_uid, media_type="movie", allow_tmdb_fallback=False)
        assert cold_hybrid["hybrid_mode"] == "content_fallback"
        assert cold_hybrid["collaborative_ready"] is False
        assert len(cold_hybrid["items"]) > 0

        # Active user with similar neighbor blends content + collaborative
        user_a = ObjectId()
        upsert_user_movie_state(user_a, 27205, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.0})
        taste_profile_service.recalculate_taste_profile(user_a)

        user_b = ObjectId()
        upsert_user_movie_state(user_b, 27205, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.0})
        upsert_user_movie_state(user_b, 181808, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.5})

        blended = recommendation_service.get_hybrid_recommendations(
            user_a,
            media_type="movie",
            content_weight=0.6,
            collaborative_weight=0.4,
            allow_tmdb_fallback=False,
            use_collab_cache=False,
        )
        assert blended["hybrid_mode"] == "blended"
        assert blended["collaborative_ready"] is True
        assert blended["hybrid_weights"] == {"content_weight": 0.6, "collaborative_weight": 0.4}
        by_id = {i["tmdb_id"]: i for i in blended["items"]}
        assert 27205 not in by_id  # watched excluded
        assert by_id[181808]["collaborative_score"] > 0
        assert "collaborative" in by_id[181808]["hybrid_sources"]
        assert "similar taste" in by_id[181808]["explanation"].lower()


def test_social_taste_compatibility_and_privacy_routes(db_app, monkeypatch):
    with db_app.app_context():
        _seed_catalog()

    client_a = db_app.test_client()
    client_b = db_app.test_client()
    user_a, _ = _login_user(client_a, monkeypatch, sub="p35-a", email="p35a@example.com", name="P35 A")
    user_b, csrf_b = _login_user(client_b, monkeypatch, sub="p35-b", email="p35b@example.com", name="P35 B")

    with db_app.app_context():
        uid_a = ObjectId(user_a["id"])
        uid_b = ObjectId(user_b["id"])

        upsert_user_movie_state(uid_a, 27205, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.0})
        upsert_user_movie_state(uid_a, 157336, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 8.5})
        upsert_user_movie_state(uid_b, 27205, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.5})
        upsert_user_movie_state(uid_b, 181808, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.0})

        taste_profile_service.recalculate_taste_profile(uid_a)
        taste_profile_service.recalculate_taste_profile(uid_b)

    # Unauthenticated blocked
    assert db_app.test_client().get("/api/recommendations/collaborative").status_code == 401
    assert db_app.test_client().get("/api/recommendations/hybrid").status_code == 401
    assert db_app.test_client().get(f"/api/users/{user_b['id']}/compatibility").status_code == 401

    # Public profile compatibility succeeds with factual overlap & discoveries
    comp_res = client_a.get(f"/api/users/{user_b['id']}/compatibility")
    assert comp_res.status_code == 200
    comp = comp_res.get_json()["data"]["compatibility"]
    assert comp["compatibility_score"] > 50.0
    assert "Science Fiction" in comp["shared_genres"]
    assert "Christopher Nolan" in comp["shared_directors"]
    assert comp["common_watched_count"] == 1
    assert comp["rating_alignment"] is not None
    assert any(d["tmdb_id"] == 181808 for d in comp["discoveries_for_requester"])
    assert any(d["tmdb_id"] == 157336 for d in comp["discoveries_for_target"])

    # Collaborative and Hybrid API endpoints succeed for User A
    assert client_a.get("/api/recommendations/collaborative").status_code == 200
    assert client_a.get("/api/recommendations/hybrid?content_weight=0.7&collaborative_weight=0.3").status_code == 200

    # When User B switches profile to private, User A is blocked (403)
    priv_res = client_b.patch(
        "/api/users/privacy",
        headers={"X-CSRF-Token": csrf_b},
        json={"profile_visibility": "private"},
    )
    assert priv_res.status_code == 200
    blocked_comp = client_a.get(f"/api/users/{user_b['id']}/compatibility")
    assert blocked_comp.status_code == 403
