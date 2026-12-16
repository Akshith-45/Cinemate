"""Tests for Phase 3, Step 3.2A: Explicit User Taste Preferences."""

from __future__ import annotations

import math

import pytest
from bson import ObjectId

from app.extensions import mongo
from app.models import (
    PREFERENCE_DIMENSIONS,
    USER_PREFERENCES_COLLECTION,
    USER_TASTE_PROFILES_COLLECTION,
    get_taste_profile,
    get_user_preferences,
    upsert_movie_feature,
    upsert_user_movie_state,
)
from app.services import preference_service, taste_profile_service
from app.utils.errors import ValidationError


def _login_user(client, monkeypatch, *, sub: str, email: str, name: str):
    def fake_verify_oauth2_token(token, req, audience):
        assert audience == "test-google-client-id.apps.googleusercontent.com"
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

    token_nonce_holder = {"nonce": ""}
    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify_oauth2_token,
    )

    init_res = client.get("/api/auth/google/init")
    assert init_res.status_code == 200
    init_data = init_res.get_json()["data"]
    token_nonce_holder["nonce"] = init_data["nonce"]

    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"token-{sub}", "state": init_data["state"]},
    )
    assert login_res.status_code in {200, 201}
    payload = login_res.get_json()["data"]
    return payload["user"], payload["csrf_token"]


def _seed_behavioural_history(user_id: ObjectId) -> None:
    upsert_movie_feature(
        550,
        "movie",
        feature_data={
            "title": "Fight Club",
            "release_year": 1999,
            "original_language": "en",
            "genres": [{"id": 18, "name": "Drama"}],
            "genre_ids": [18],
            "keywords": [{"name": "identity"}],
            "keyword_names": ["identity"],
            "themes": ["identity"],
            "storytelling_patterns": ["twist_ending"],
            "tone": ["dark"],
            "directors": [{"id": 7467, "name": "David Fincher"}],
            "cast": [{"id": 287, "name": "Brad Pitt"}],
            "normalized_tags": [
                "genre:drama",
                "kw:identity",
                "theme:identity",
                "pattern:twist_ending",
                "tone:dark",
                "person:7467",
                "person:287",
                "lang:en",
                "decade:1990s",
            ],
        },
    )
    upsert_user_movie_state(
        user_id,
        550,
        "movie",
        updates={
            "watched": True,
            "watch_count": 1,
            "liked": True,
            "rating": 9.0,
        },
    )


def test_new_user_without_preferences_returns_empty_defaults(db_app):
    with db_app.app_context():
        user_id = ObjectId()
        prefs = preference_service.get_preferences(user_id)

        assert prefs["id"] is None
        assert prefs["user_id"] == str(user_id)
        assert prefs["has_explicit_preferences"] is False
        for dim in PREFERENCE_DIMENSIONS:
            assert prefs[dim] == {"positive": [], "negative": []}


def test_create_retrieve_update_reset_delete_across_all_dimensions(db_app):
    with db_app.app_context():
        user_id = ObjectId()
        payload = {
            "genres": {
                "positive": [
                    {"key": "Science Fiction", "weight": 0.8},
                    {"key": "Thriller", "weight": 0.2},
                ],
                "negative": ["Horror"],
            },
            "themes": {"positive": ["Identity", "Survival"], "negative": ["Slapstick"]},
            "keywords": {"positive": [{"name": "Time Loop", "weight": 0.6}, {"name": "Space", "weight": 0.4}]},
            "storytelling_patterns": {"positive": ["Nonlinear Narrative"], "negative": ["Cliffhanger"]},
            "tones": {"positive": ["Atmospheric"], "negative": ["Campy"]},
            "directors": {"positive": [{"id": 525, "name": "Christopher Nolan", "weight": 1.0}]},
            "actors": {"positive": ["Cillian Murphy"], "negative": ["Actor X"]},
            "languages": {"positive": ["EN", "ja"], "negative": ["fr"]},
            "decades": {"positive": ["1990", "2010s"], "negative": ["1950s"]},
        }

        created = preference_service.create_or_replace_preferences(user_id, payload)
        assert created["has_explicit_preferences"] is True
        assert created["genres"]["positive"][0]["key"] == "science_fiction"
        assert math.isclose(sum(i["weight"] for i in created["genres"]["positive"]), 1.0, rel_tol=1e-5)
        assert created["genres"]["negative"][0] == {"key": "horror", "label": "Horror", "weight": 1.0}
        assert created["directors"]["positive"][0]["key"] == "525"
        assert created["languages"]["positive"][0]["key"] == "en"
        assert [i["key"] for i in created["decades"]["positive"]] == ["1990s", "2010s"]

        fetched = preference_service.get_preferences(user_id)
        assert fetched["id"] == created["id"]
        assert fetched["themes"]["positive"] == created["themes"]["positive"]

        # Partial update preserves untouched dimensions
        updated = preference_service.update_preferences(
            user_id,
            {"genres": {"positive": ["Drama"], "negative": []}},
        )
        assert updated["genres"]["positive"] == [{"key": "drama", "label": "Drama", "weight": 1.0}]
        assert updated["genres"]["negative"] == []
        assert updated["tones"] == created["tones"]
        assert updated["decades"] == created["decades"]

        # Reset clears all dimensions while preserving document
        reset_doc = preference_service.reset_preferences(user_id)
        assert reset_doc["has_explicit_preferences"] is False
        for dim in PREFERENCE_DIMENSIONS:
            assert reset_doc[dim] == {"positive": [], "negative": []}
        assert get_user_preferences(user_id) is not None

        # Delete removes document
        deleted = preference_service.delete_preferences(user_id)
        assert deleted == {"deleted": True, "user_id": str(user_id)}
        assert get_user_preferences(user_id) is None


def test_weight_validation_and_conflict_rejection(db_app):
    with db_app.app_context():
        user_id = ObjectId()

        with pytest.raises(ValidationError):
            preference_service.create_or_replace_preferences(
                user_id,
                {"genres": {"positive": [{"key": "drama", "weight": 0}]}},
            )

        with pytest.raises(ValidationError):
            preference_service.create_or_replace_preferences(
                user_id,
                {"genres": {"positive": [{"key": "drama", "weight": 1.5}]}},
            )

        with pytest.raises(ValidationError):
            preference_service.create_or_replace_preferences(
                user_id,
                {"genres": {"positive": [{"key": "drama", "weight": True}]}},
            )

        with pytest.raises(ValidationError):
            preference_service.create_or_replace_preferences(
                user_id,
                {"decades": {"positive": ["1995s"]}},
            )

        with pytest.raises(ValidationError):
            preference_service.create_or_replace_preferences(
                user_id,
                {"genres": {"positive": ["Drama"], "negative": ["drama"]}},
            )

        with pytest.raises(ValidationError):
            preference_service.update_preferences(user_id, {})


def test_explicit_and_behavioural_profiles_stay_strictly_separate_and_blend(db_app):
    with db_app.app_context():
        user_id = ObjectId()
        _seed_behavioural_history(user_id)
        behavioural_before = taste_profile_service.recalculate_taste_profile(user_id)
        assert behavioural_before["insufficient_history"] is False

        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction"], "negative": ["Horror"]},
                "directors": {"positive": [{"id": 525, "name": "Christopher Nolan"}]},
            },
        )

        # Neither source overwrites the other
        behavioural_after = get_taste_profile(user_id)
        assert behavioural_after["net_tag_scores"] == behavioural_before["net_tag_scores"]
        assert "genre:science_fiction" not in behavioural_after["net_tag_scores"]

        combined = preference_service.get_combined_taste_vector(user_id)
        assert combined["has_explicit_preferences"] is True
        assert combined["has_behavioural_profile"] is True
        assert combined["ready_for_recommendations"] is True
        assert math.isclose(combined["weights"]["effective_explicit_weight"], 0.6, rel_tol=1e-5)
        assert math.isclose(combined["weights"]["effective_behavioural_weight"], 0.4, rel_tol=1e-5)
        assert combined["combined_tag_scores"]["genre:science_fiction"] == 0.6
        assert combined["combined_tag_scores"]["genre:horror"] == -0.6
        assert combined["combined_tag_scores"]["person:525"] == 0.6
        assert combined["combined_tag_scores"]["genre:drama"] > 0

        # Custom blend weights
        custom_combined = preference_service.get_combined_taste_vector(
            user_id,
            explicit_weight=0.25,
            behavioural_weight=0.75,
        )
        assert custom_combined["combined_tag_scores"]["genre:science_fiction"] == 0.25

        # Resetting explicit preferences leaves behavioural profile intact
        preference_service.reset_preferences(user_id)
        assert get_taste_profile(user_id)["net_tag_scores"] == behavioural_before["net_tag_scores"]

        # Behavioural-only fallback assigns 100% effective weight to behavioural profile
        fallback_combined = preference_service.get_combined_taste_vector(user_id)
        assert fallback_combined["has_explicit_preferences"] is False
        assert fallback_combined["has_behavioural_profile"] is True
        assert fallback_combined["weights"]["effective_behavioural_weight"] == 1.0
        assert fallback_combined["weights"]["effective_explicit_weight"] == 0.0

        # Collections remain distinct in MongoDB
        assert mongo.get_db()[USER_PREFERENCES_COLLECTION].count_documents({"user_id": user_id}) == 1
        assert mongo.get_db()[USER_TASTE_PROFILES_COLLECTION].count_documents({"user_id": user_id}) == 1


def test_preference_routes_auth_csrf_ownership_and_crud(db_app, monkeypatch):
    client = db_app.test_client()

    # Unauthenticated requests are rejected
    assert client.get("/api/preferences").status_code == 401
    assert client.post("/api/preferences", json={"genres": {"positive": ["Drama"]}}).status_code == 401

    user_a, csrf_a = _login_user(
        client,
        monkeypatch,
        sub="pref-sub-a",
        email="pref-a@example.com",
        name="Pref User A",
    )

    # Missing CSRF rejected on state-changing endpoints
    no_csrf = client.post("/api/preferences", json={"genres": {"positive": ["Drama"]}})
    assert no_csrf.status_code == 403

    # Create preferences for User A
    create_res = client.post(
        "/api/preferences",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "genres": {"positive": ["Drama", "Mystery"], "negative": ["Horror"]},
            "languages": {"positive": ["en"]},
        },
    )
    assert create_res.status_code == 201
    assert create_res.get_json()["data"]["preferences"]["has_explicit_preferences"] is True

    # Combined endpoint
    combined_res = client.get("/api/preferences/combined?explicit_weight=0.7&behavioural_weight=0.3")
    assert combined_res.status_code == 200
    combined_data = combined_res.get_json()["data"]["combined_profile"]
    assert combined_data["has_explicit_preferences"] is True
    assert "genre:drama" in combined_data["combined_tag_scores"]

    # Login User B in a separate test client to verify ownership enforcement
    client_b = db_app.test_client()
    user_b, csrf_b = _login_user(
        client_b,
        monkeypatch,
        sub="pref-sub-b",
        email="pref-b@example.com",
        name="Pref User B",
    )
    assert user_a["id"] != user_b["id"]

    # User B cannot read or modify User A's preferences
    assert client_b.get(f"/api/users/{user_a['id']}/preferences").status_code == 403
    assert (
        client_b.put(
            f"/api/users/{user_a['id']}/preferences",
            headers={"X-CSRF-Token": csrf_b},
            json={"genres": {"positive": ["Comedy"]}},
        ).status_code
        == 403
    )

    # User A can access own user-scoped endpoint, reset, and delete
    own_res = client.get(f"/api/users/{user_a['id']}/preferences")
    assert own_res.status_code == 200

    reset_res = client.post("/api/preferences/reset", headers={"X-CSRF-Token": csrf_a})
    assert reset_res.status_code == 200
    assert reset_res.get_json()["data"]["preferences"]["has_explicit_preferences"] is False

    del_res = client.delete("/api/preferences", headers={"X-CSRF-Token": csrf_a})
    assert del_res.status_code == 200
    assert del_res.get_json()["data"]["deleted"] is True
