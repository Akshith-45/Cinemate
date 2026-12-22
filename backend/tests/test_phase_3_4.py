"""Tests for Phase 3.4: Adaptive Taste Learning, Recommendation Feedback & AI Cinematic Personality."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.extensions import mongo
from app.models import (
    create_review,
    upsert_movie_feature,
    upsert_user_movie_state,
)
from app.models.recommendation_feedback_model import RECOMMENDATION_FEEDBACK_COLLECTION
from app.services import (
    ai_gist_service,
    personality_service,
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


def _seed_movies() -> None:
    upsert_movie_feature(
        27205,
        "movie",
        feature_data={
            "title": "Inception",
            "release_year": 2010,
            "release_date": "2010-01-01",
            "original_language": "en",
            "popularity": 120.0,
            "vote_average": 8.4,
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            "themes": ["psychological"],
            "storytelling_patterns": ["non_linear"],
            "tone": ["cerebral"],
            "directors": [{"id": 525, "name": "Christopher Nolan"}],
            "cast": [{"id": 6193, "name": "Leonardo DiCaprio"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:thriller",
                "theme:psychological",
                "pattern:non_linear",
                "tone:cerebral",
                "person:525",
                "person:6193",
                "lang:en",
                "decade:2010s",
            ],
        },
    )
    upsert_movie_feature(
        157336,
        "movie",
        feature_data={
            "title": "Interstellar",
            "release_year": 2014,
            "release_date": "2014-01-01",
            "original_language": "en",
            "popularity": 130.0,
            "vote_average": 8.4,
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}],
            "themes": ["space_exploration"],
            "storytelling_patterns": [],
            "tone": ["cerebral"],
            "directors": [{"id": 525, "name": "Christopher Nolan"}],
            "cast": [{"id": 10297, "name": "Matthew McConaughey"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:drama",
                "theme:space_exploration",
                "tone:cerebral",
                "person:525",
                "person:10297",
                "lang:en",
                "decade:2010s",
            ],
        },
    )
    upsert_movie_feature(
        181808,
        "movie",
        feature_data={
            "title": "Coherence",
            "release_year": 2013,
            "release_date": "2013-01-01",
            "original_language": "en",
            "popularity": 18.0,
            "vote_average": 7.6,
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            "themes": ["psychological"],
            "storytelling_patterns": ["plot_twist"],
            "tone": ["suspenseful"],
            "directors": [{"id": 90001, "name": "James Ward Byrkit"}],
            "cast": [{"id": 90002, "name": "Emily Baldoni"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:thriller",
                "theme:psychological",
                "pattern:plot_twist",
                "tone:suspenseful",
                "person:90001",
                "person:90002",
                "lang:en",
                "decade:2010s",
            ],
        },
    )
    upsert_movie_feature(
        1124,
        "movie",
        feature_data={
            "title": "The Prestige",
            "release_year": 2006,
            "release_date": "2006-01-01",
            "original_language": "en",
            "popularity": 45.0,
            "vote_average": 8.2,
            "genres": [{"id": 18, "name": "Drama"}, {"id": 9648, "name": "Mystery"}],
            "themes": ["psychological"],
            "storytelling_patterns": ["non_linear"],
            "tone": ["suspenseful"],
            "directors": [{"id": 525, "name": "Christopher Nolan"}],
            "cast": [{"id": 3894, "name": "Christian Bale"}],
            "normalized_tags": [
                "genre:drama",
                "genre:mystery",
                "theme:psychological",
                "pattern:non_linear",
                "tone:suspenseful",
                "person:525",
                "person:3894",
                "lang:en",
                "decade:2000s",
            ],
        },
    )


def test_adaptive_taste_evolving_interests_and_explicit_separation(db_app):
    with db_app.app_context():
        _seed_movies()
        user_id = ObjectId()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        old_dt = now - timedelta(days=120)

        preference_service.create_or_replace_preferences(
            user_id,
            {"genres": {"positive": ["Comedy"]}},
        )

        # Older watch: Interstellar (Sci-Fi + Drama)
        upsert_user_movie_state(
            user_id,
            157336,
            "movie",
            updates={"watched": True, "watch_count": 1, "last_watched_at": old_dt},
        )
        # Recent watches: Inception + Coherence (Thriller + psychological rising)
        upsert_user_movie_state(
            user_id,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 2, "liked": True, "rating": 9.0, "last_watched_at": now},
        )
        upsert_user_movie_state(
            user_id,
            181808,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 8.5, "last_watched_at": now},
        )

        profile = taste_profile_service.recalculate_taste_profile(user_id, now=now)
        evolving = profile["supporting_activity"]["evolving_interests"]
        rising_genre_labels = [g["label"] for g in evolving["rising_genres"]]
        assert "Thriller" in rising_genre_labels
        assert evolving["rising_themes"][0]["label"].lower() == "psychological"

        # Explicit preferences remain untouched
        explicit = preference_service.get_preferences(user_id)
        assert explicit["genres"]["positive"][0]["key"] == "comedy"


def test_recommendation_feedback_crud_and_title_scoped_ranking_impact(db_app):
    with db_app.app_context():
        _seed_movies()
        user_id = ObjectId()
        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction", "Thriller"]},
                "directors": {"positive": [{"id": 525, "name": "Christopher Nolan"}]},
            },
        )

        # Dislike Interstellar (157336) -> must demote Interstellar ONLY, NOT Inception (same genre & director)
        fb = recommendation_feedback_service.submit_feedback(
            user_id,
            tmdb_id=157336,
            media_type="movie",
            feedback_type="disliked",
            reason="Not in the mood for space slow-burn",
        )
        assert fb["feedback_type"] == "disliked"

        # Duplicate upsert updates same record without creating duplicate rows
        recommendation_feedback_service.submit_feedback(
            user_id,
            tmdb_id=181808,
            media_type="movie",
            feedback_type="not_interested",
        )
        recommendation_feedback_service.submit_feedback(
            user_id,
            tmdb_id=181808,
            media_type="movie",
            feedback_type="already_watched",
        )
        assert mongo.get_db()[RECOMMENDATION_FEEDBACK_COLLECTION].count_documents({"user_id": user_id}) == 2

        recs = recommendation_service.get_recommendations(user_id, media_type="movie")
        rec_ids = [item["tmdb_id"] for item in recs["items"]]
        # already_watched (181808) excluded by default; Inception remains top; disliked Interstellar sinks below Prestige
        assert 181808 not in rec_ids
        assert rec_ids[0] == 27205
        assert rec_ids.index(157336) > rec_ids.index(1124)

        # Reverse dislike -> Interstellar recovers
        removed = recommendation_feedback_service.remove_feedback(
            user_id,
            tmdb_id=157336,
            media_type="movie",
        )
        assert removed["deleted"] is True
        recs_after = recommendation_service.get_recommendations(user_id, media_type="movie")
        rec_ids_after = [item["tmdb_id"] for item in recs_after["items"]]
        assert rec_ids_after.index(157336) < rec_ids_after.index(1124)


def test_personality_evidence_low_activity_and_gist_regeneration(db_app):
    with db_app.app_context():
        _seed_movies()

        # 1. Low-activity user receives honest low-confidence result
        new_uid = ObjectId()
        low_gist = ai_gist_service.get_or_generate_gist(new_uid)
        assert low_gist["insufficient_activity"] is True
        assert low_gist["confidence"] == 0.0
        assert low_gist["gist"]["status"] == "insufficient_activity"
        assert low_gist["gist"]["allegations"] == []

        # 2. Active user gets evidence-grounded, unique Gist
        user_id = ObjectId()
        upsert_user_movie_state(
            user_id,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 3, "liked": True, "rating": 9.5},
        )
        upsert_user_movie_state(
            user_id,
            157336,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 9.0},
        )
        upsert_user_movie_state(
            user_id,
            181808,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 8.5},
        )
        create_review(
            user_id=user_id,
            tmdb_id=27205,
            media_type="movie",
            title="Mind bending",
            body="Still thinking about the ending.",
            verdict_id="masterpiece",
        )
        taste_profile_service.recalculate_taste_profile(user_id)

        first = ai_gist_service.get_or_generate_gist(user_id)
        assert first["regenerated"] is True
        assert first["version"] == 1
        assert first["insufficient_activity"] is False
        assert first["evidence_snapshot"]["most_rewatched"]["title"] == "Inception"
        assert first["evidence_snapshot"]["top_directors"][0]["name"] == "Christopher Nolan"
        assert first["gist"].get("headline") or first["gist"].get("title")
        assert first["gist"].get("vibe_summary") or first["gist"].get("allegation")
        assert first["gist"].get("narrative") or first["gist"].get("roast")
        assert first["gist"].get("generation_version") == "6.0"
        assert first["gist"].get("provider_status") in {"success", "fallback"}
        combined_text = " ".join(
            [
                str(first["gist"].get("headline") or ""),
                str(first["gist"].get("vibe_summary") or ""),
                str(first["gist"].get("narrative") or ""),
                " ".join(first["gist"].get("observations") or []),
            ]
        )
        assert "Christopher Nolan" in combined_text or "Inception" in combined_text or "Science Fiction" in combined_text

        # Calling again without taste changes does NOT regenerate
        cached = ai_gist_service.get_or_generate_gist(user_id)
        assert cached["regenerated"] is False
        assert cached["version"] == 1

        # Material taste change triggers regeneration (version 2)
        upsert_user_movie_state(
            user_id,
            1124,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 8.5},
        )
        taste_profile_service.recalculate_taste_profile(user_id)
        updated = ai_gist_service.get_or_generate_gist(user_id)
        assert updated["regenerated"] is True
        assert updated["version"] == 2


def test_ai_provider_fallback_chain_and_prompt_builder(db_app):
    from app.services.gist_prompt_service import build_gist_system_prompt, build_gist_user_prompt

    with db_app.app_context():
        evidence = {
            "insufficient_activity": False,
            "titles_engaged": 4,
            "watched_count": 4,
            "top_genres": [{"name": "Thriller", "count": 3}],
            "mainstream_ratio": 0.5,
            "niche_ratio": 0.5,
        }
        sys_prompt = build_gist_system_prompt(humour_level=3, language="en")
        user_prompt = build_gist_user_prompt(evidence)
        assert "never invent" in sys_prompt.lower()
        assert "no mandatory structure" in sys_prompt.lower()
        assert "Thriller" in user_prompt

        def failing_gemini(ev, meme):
            raise RuntimeError("Gemini quota exhausted")

        def working_groq(ev, meme):
            return {
                "title": "Groq Test Title",
                "allegations": [
                    "Allegation one grounded in Thriller.",
                    "Allegation two grounded in 4 watches.",
                    "Allegation three grounded in 50/50 split.",
                ],
                "punchline": "Groq fallback punchline.",
            }

        res = ai_gist_service.generate_gist_from_evidence(
            evidence,
            providers={"gemini": failing_gemini, "groq": working_groq},
        )
        assert res["provider_used"] == "groq"
        assert res["title"] == "Groq Test Title"
        assert res["generation_version"] == "6.0"
        assert res["provider_status"] == "success"

        # Both failing falls back safely to local evidence composer
        res_safe = ai_gist_service.generate_gist_from_evidence(
            evidence,
            providers={"gemini": failing_gemini, "groq": failing_gemini},
        )
        assert res_safe["provider_used"] == "evidence_fallback"
        assert res_safe["provider_status"] == "fallback"
        assert len(res_safe["allegations"]) >= 2
        assert res_safe["generation_version"] == "6.0"
        assert res_safe["provider_status"] == "fallback"


def test_feedback_and_gist_routes_auth_csrf_ownership_and_validation(db_app, monkeypatch):
    with db_app.app_context():
        _seed_movies()

    client = db_app.test_client()
    assert client.get("/api/recommendations/feedback").status_code == 401
    assert client.get("/api/gist").status_code == 401
    assert client.post("/api/gist/regenerate").status_code == 401

    user_a, csrf_a = _login_user(
        client,
        monkeypatch,
        sub="p34-sub-a",
        email="p34-a@example.com",
        name="Phase 34 User A",
    )

    # CSRF enforced
    assert (
        client.put(
            "/api/recommendations/feedback",
            json={"tmdb_id": 27205, "feedback_type": "liked"},
        ).status_code
        == 403
    )

    # Validation rejects unsupported feedback_type
    bad_fb = client.put(
        "/api/recommendations/feedback",
        headers={"X-CSRF-Token": csrf_a},
        json={"tmdb_id": 27205, "feedback_type": "meh"},
    )
    assert bad_fb.status_code == 400

    # Valid feedback PUT, GET, DELETE
    put_res = client.put(
        "/api/recommendations/feedback",
        headers={"X-CSRF-Token": csrf_a},
        json={"tmdb_id": 27205, "media_type": "movie", "feedback_type": "liked"},
    )
    assert put_res.status_code == 200
    assert len(client.get("/api/recommendations/feedback").get_json()["data"]["feedback"]) == 1

    del_res = client.delete(
        "/api/recommendations/feedback",
        headers={"X-CSRF-Token": csrf_a},
        json={"tmdb_id": 27205, "media_type": "movie"},
    )
    assert del_res.status_code == 200
    assert del_res.get_json()["data"]["deleted"] is True

    # Gist GET and forced regenerate
    gist_res = client.get("/api/gist")
    assert gist_res.status_code == 200
    assert gist_res.get_json()["data"]["gist"]["version"] == 1

    regen_res = client.post("/api/gist/regenerate", headers={"X-CSRF-Token": csrf_a})
    assert regen_res.status_code == 200
    assert regen_res.get_json()["data"]["gist"]["version"] == 2

    # User B cannot access User A's private Gist
    client_b = db_app.test_client()
    user_b, csrf_b = _login_user(
        client_b,
        monkeypatch,
        sub="p34-sub-b",
        email="p34-b@example.com",
        name="Phase 34 User B",
    )
    assert client_b.get(f"/api/users/{user_a['id']}/gist").status_code == 403
    assert client.get(f"/api/users/{user_a['id']}/gist").status_code == 200

    # Public profile Gist: User B can view User A's stored public profile Gist (no raw evidence_snapshot)
    pub_res = client_b.get(f"/api/users/{user_a['id']}/profile-gist")
    assert pub_res.status_code == 200
    pub_data = pub_res.get_json()["data"]
    assert pub_data["gist"]["user_id"] == user_a["id"]
    assert "evidence_snapshot" not in pub_data["gist"]
    assert pub_data["gist"]["gist"]["title"]

    # If User B has not generated a Gist yet, viewing User B's profile-gist does NOT auto-generate one
    empty_b = client.get(f"/api/users/{user_b['id']}/profile-gist")
    assert empty_b.status_code == 200
    assert empty_b.get_json()["data"]["status"] == "not_generated"
    assert empty_b.get_json()["data"]["gist"] is None

    # Disabling show_gist blocks User B via direct API request (403), owner still sees 200
    assert (
        client.patch(
            "/api/users/privacy",
            headers={"X-CSRF-Token": csrf_a},
            json={"show_gist": False},
        ).status_code
        == 200
    )
    assert client_b.get(f"/api/users/{user_a['id']}/profile-gist").status_code == 403
    assert client.get(f"/api/users/{user_a['id']}/profile-gist").status_code == 200

    # Private profile also blocks User B even if show_gist is True
    assert (
        client.patch(
            "/api/users/privacy",
            headers={"X-CSRF-Token": csrf_a},
            json={"show_gist": True, "profile_visibility": "private"},
        ).status_code
        == 200
    )
    assert client_b.get(f"/api/users/{user_a['id']}/profile-gist").status_code == 403
