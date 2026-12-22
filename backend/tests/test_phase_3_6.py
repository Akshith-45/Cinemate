"""Tests for Phase 3.6: Recommendation Explanations, Personalised Homepage & Hidden Gems."""

from __future__ import annotations

from bson import ObjectId

from app.models import upsert_movie_feature, upsert_user_movie_state
from app.services import (
    collaborative_service,
    hidden_gems_service,
    homepage_service,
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


def _seed_diverse_catalog() -> None:
    entries = [
        # Mainstream Sci-Fi/Thriller
        (27205, "movie", "Inception", [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}], ["psychological"], ["non_linear"], ["cerebral"], [{"id": 525, "name": "Christopher Nolan"}], 120.0, 8.4),
        (157336, "movie", "Interstellar", [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}], ["space_exploration"], [], ["cerebral"], [{"id": 525, "name": "Christopher Nolan"}], 130.0, 8.4),
        (1124, "movie", "The Prestige", [{"id": 18, "name": "Drama"}, {"id": 9648, "name": "Mystery"}], ["psychological"], ["non_linear"], ["suspenseful"], [{"id": 525, "name": "Christopher Nolan"}], 65.0, 8.2),
        # Hidden Gems (popularity <= 45, vote_average >= 6.8)
        (181808, "movie", "Coherence", [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}], ["psychological"], ["plot_twist"], ["suspenseful"], [{"id": 90001, "name": "James Ward Byrkit"}], 18.0, 7.6),
        (49047, "movie", "Primer", [{"id": 878, "name": "Science Fiction"}], ["time_travel"], ["non_linear"], ["cerebral"], [{"id": 90002, "name": "Shane Carruth"}], 14.0, 7.0),
        # Beyond usual genres (Animation/Mystery with matching psychological theme)
        (10494, "movie", "Perfect Blue", [{"id": 16, "name": "Animation"}, {"id": 9648, "name": "Mystery"}], ["psychological"], ["plot_twist"], ["dark"], [{"id": 90003, "name": "Satoshi Kon"}], 35.0, 8.3),
        # Obscure IRRELEVANT documentary (must NOT appear as Hidden Gem for Sci-Fi/Thriller user)
        (777901, "movie", "Random Unpopular Doc", [{"id": 99, "name": "Documentary"}], ["sports"], [], ["informative"], [{"id": 90004, "name": "Doc Dir"}], 5.0, 7.5),
        # TV show
        (70523, "tv", "Dark", [{"id": 878, "name": "Science Fiction"}, {"id": 9648, "name": "Mystery"}], ["time_travel", "psychological"], ["non_linear"], ["cerebral"], [], 40.0, 8.4),
    ]
    for tid, mtype, title, genres, themes, patterns, tone, directors, pop, vote in entries:
        tags = [f"genre:{g['name'].lower().replace(' ', '_')}" for g in genres]
        tags.extend(f"theme:{t}" for t in themes)
        tags.extend(f"pattern:{p}" for p in patterns)
        tags.extend(f"tone:{tn}" for tn in tone)
        tags.extend(f"person:{d['id']}" for d in directors)
        tags.extend(["lang:en", "decade:2010s"])
        upsert_movie_feature(
            tid,
            mtype,
            feature_data={
                "title": title,
                "release_year": 2013,
                "release_date": "2013-01-01",
                "original_language": "en",
                "popularity": pop,
                "vote_average": vote,
                "genres": genres,
                "themes": themes,
                "storytelling_patterns": patterns,
                "tone": tone,
                "directors": directors,
                "normalized_tags": tags,
            },
        )


def test_hidden_gems_relevance_quality_and_exclusions(db_app):
    with db_app.app_context():
        collaborative_service.clear_collaborative_cache()
        _seed_diverse_catalog()
        user_id = ObjectId()

        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction", "Thriller"]},
                "themes": {"positive": ["Psychological", "Time Travel"]},
            },
        )
        # User already watched Primer -> excluded
        upsert_user_movie_state(
            user_id,
            49047,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 8.0},
        )

        gems = hidden_gems_service.get_hidden_gems(user_id, media_type="all")
        gem_ids = [(g["media_type"], g["tmdb_id"]) for g in gems["items"]]

        assert ("movie", 49047) not in gem_ids  # watched excluded
        assert ("movie", 777901) not in gem_ids  # obscure irrelevant excluded
        assert ("movie", 181808) in gem_ids  # Coherence included
        assert ("tv", 70523) in gem_ids  # Dark (TV) included
        for item in gems["items"]:
            assert item["popularity"] <= 45.0
            assert item["vote_average"] >= 6.8
            assert item["is_hidden_gem"] is True
            assert "gem" in item["explanation"].lower()


def test_personalised_homepage_sections_no_duplicates_and_cold_start(db_app):
    with db_app.app_context():
        collaborative_service.clear_collaborative_cache()
        _seed_diverse_catalog()

        # Cold-start user receives valid non-fabricated fallback sections
        cold_uid = ObjectId()
        cold_hp = homepage_service.get_personalised_homepage(cold_uid, allow_tmdb_fallback=False)
        assert cold_hp["cold_start"] is True
        assert len(cold_hp["sections"]) >= 1

        # Active user with explicit + behavioural + collaborative signals
        user_id = ObjectId()
        upsert_user_movie_state(user_id, 27205, "movie", updates={"watched": True, "watch_count": 2, "liked": True, "rating": 9.5})
        taste_profile_service.recalculate_taste_profile(user_id)
        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction", "Thriller"]},
                "directors": {"positive": [{"id": 525, "name": "Christopher Nolan"}]},
            },
        )

        neighbor = ObjectId()
        upsert_user_movie_state(neighbor, 27205, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.0})
        upsert_user_movie_state(neighbor, 181808, "movie", updates={"watched": True, "watch_count": 1, "liked": True, "rating": 9.5})

        hp = homepage_service.get_personalised_homepage(user_id, media_type="all", section_limit=2, allow_tmdb_fallback=False)
        assert hp["cold_start"] is False
        assert len(hp["sections"]) >= 2

        # Strict cross-section duplicate prevention
        all_keys: list[tuple[str, int]] = []
        for section in hp["sections"]:
            for item in section["items"]:
                all_keys.append((item["media_type"], int(item["tmdb_id"])))
        assert len(all_keys) == len(set(all_keys))
        assert ("movie", 27205) not in all_keys  # watched excluded

        # Feedback not_interested excludes title across all homepage sections
        recommendation_feedback_service.submit_feedback(
            user_id, tmdb_id=157336, media_type="movie", feedback_type="not_interested"
        )
        hp_after = homepage_service.get_personalised_homepage(user_id, media_type="all", section_limit=4, allow_tmdb_fallback=False)
        after_keys = {(i["media_type"], int(i["tmdb_id"])) for s in hp_after["sections"] for i in s["items"]}
        assert ("movie", 157336) not in after_keys


def test_phase_3_6_routes_auth_explanations_sections_and_hidden_gems(db_app, monkeypatch):
    with db_app.app_context():
        _seed_diverse_catalog()

    client = db_app.test_client()
    assert client.get("/api/recommendations/homepage").status_code == 401
    assert client.get("/api/recommendations/hidden-gems").status_code == 401
    assert client.get("/api/recommendations/sections/hidden_gems").status_code == 401
    assert client.get("/api/recommendations/explain/181808").status_code == 401

    _user, csrf = _login_user(client, monkeypatch, sub="p36-sub", email="p36@example.com", name="P36 User")
    client.post(
        "/api/preferences",
        headers={"X-CSRF-Token": csrf},
        json={"genres": {"positive": ["Science Fiction", "Thriller"]}},
    )

    hp_res = client.get("/api/recommendations/homepage?media_type=all&section_limit=4")
    assert hp_res.status_code == 200
    assert len(hp_res.get_json()["data"]["homepage"]["sections"]) >= 1

    gems_res = client.get("/api/recommendations/hidden-gems?media_type=movie&page=1&limit=5")
    assert gems_res.status_code == 200
    assert len(gems_res.get_json()["data"]["hidden_gems"]["items"]) >= 1

    sec_res = client.get("/api/recommendations/sections/hidden_gems?page=1&limit=5")
    assert sec_res.status_code == 200

    unknown_sec = client.get("/api/recommendations/sections/does_not_exist")
    assert unknown_sec.status_code == 404

    explain_res = client.get("/api/recommendations/explain/181808?media_type=movie")
    assert explain_res.status_code == 200
    exp = explain_res.get_json()["data"]["explanation"]
    assert exp["title"] == "Coherence"
    assert "Science Fiction" in exp["explanation"] or "Thriller" in exp["explanation"]
