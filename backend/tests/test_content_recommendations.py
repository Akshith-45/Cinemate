"""Tests for Phase 3, Step 3.3: Content-Based Recommendation Engine."""

from __future__ import annotations

from bson import ObjectId

from app.models import upsert_movie_feature, upsert_user_movie_state
from app.services import preference_service, recommendation_service, taste_profile_service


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


def _seed_catalog() -> None:
    # 1. Strong positive match: Nolan sci-fi/thriller with psychological & non_linear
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
            "genre_ids": [878, 53],
            "keywords": [{"name": "dream"}, {"name": "heist"}],
            "keyword_names": ["dream", "heist"],
            "themes": ["psychological", "heist"],
            "storytelling_patterns": ["non_linear"],
            "tone": ["cerebral", "suspenseful"],
            "directors": [{"id": 525, "name": "Christopher Nolan"}],
            # Include Nolan in cast as well to test no double-counting of person:525
            "cast": [{"id": 525, "name": "Christopher Nolan"}, {"id": 6193, "name": "Leonardo DiCaprio"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:thriller",
                "kw:dream",
                "kw:heist",
                "theme:psychological",
                "theme:heist",
                "pattern:non_linear",
                "tone:cerebral",
                "tone:suspenseful",
                "person:525",
                "person:6193",
                "lang:en",
                "decade:2010s",
            ],
        },
    )

    # 2. Secondary positive match: Sci-fi drama
    upsert_movie_feature(
        157336,
        "movie",
        feature_data={
            "title": "Interstellar",
            "release_year": 2014,
            "release_date": "2014-01-01",
            "original_language": "en",
            "popularity": 150.0,
            "vote_average": 8.4,
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}],
            "genre_ids": [878, 18],
            "keywords": [{"name": "space"}],
            "keyword_names": ["space"],
            "themes": ["space_exploration"],
            "storytelling_patterns": [],
            "tone": ["cerebral", "emotional"],
            "directors": [{"id": 525, "name": "Christopher Nolan"}],
            "cast": [{"id": 10297, "name": "Matthew McConaughey"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:drama",
                "kw:space",
                "theme:space_exploration",
                "tone:cerebral",
                "tone:emotional",
                "person:525",
                "person:10297",
                "lang:en",
                "decade:2010s",
            ],
        },
    )

    # 3. Negative preference match: Horror
    upsert_movie_feature(
        493922,
        "movie",
        feature_data={
            "title": "Hereditary",
            "release_year": 2018,
            "release_date": "2018-01-01",
            "original_language": "en",
            "popularity": 90.0,
            "vote_average": 7.3,
            "genres": [{"id": 27, "name": "Horror"}],
            "genre_ids": [27],
            "keywords": [{"name": "cult"}],
            "keyword_names": ["cult"],
            "themes": ["family_dynamics"],
            "storytelling_patterns": [],
            "tone": ["dark"],
            "directors": [{"id": 1111, "name": "Ari Aster"}],
            "cast": [{"id": 2222, "name": "Toni Collette"}],
            "normalized_tags": ["genre:horror", "kw:cult", "tone:dark", "lang:en", "decade:2010s"],
        },
    )

    # 4. TV show match
    upsert_movie_feature(
        70523,
        "tv",
        feature_data={
            "title": "Dark",
            "release_year": 2017,
            "release_date": "2017-01-01",
            "original_language": "de",
            "popularity": 110.0,
            "vote_average": 8.4,
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 9648, "name": "Mystery"}],
            "genre_ids": [878, 9648],
            "keywords": [{"name": "time travel"}],
            "keyword_names": ["time travel"],
            "themes": ["time_travel", "psychological"],
            "storytelling_patterns": ["non_linear"],
            "tone": ["cerebral", "suspenseful"],
            "directors": [],
            "cast": [{"id": 3333, "name": "Louis Hofmann"}],
            "normalized_tags": [
                "genre:science_fiction",
                "genre:mystery",
                "kw:time_travel",
                "theme:time_travel",
                "theme:psychological",
                "pattern:non_linear",
                "tone:cerebral",
                "lang:de",
                "decade:2010s",
            ],
        },
    )

    # 5. Incomplete / sparse movie features (missing keywords, directors, cast, release_year)
    upsert_movie_feature(
        99999,
        "movie",
        feature_data={
            "title": "Minimal Indie Film",
            "genres": [],
            "normalized_tags": [],
        },
    )


def test_positive_negative_matching_no_double_counting_and_determinism(db_app):
    with db_app.app_context():
        _seed_catalog()
        user_id = ObjectId()

        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction", "Thriller"], "negative": ["Horror"]},
                "themes": {"positive": ["Psychological"]},
                "storytelling_patterns": {"positive": ["Non Linear"]},
                "tones": {"positive": ["Cerebral"]},
                "directors": {"positive": [{"id": 525, "name": "Christopher Nolan"}]},
                "languages": {"positive": ["en"]},
                "decades": {"positive": ["2010s"]},
            },
        )

        res1 = recommendation_service.get_recommendations(user_id, media_type="movie")
        res2 = recommendation_service.get_recommendations(user_id, media_type="movie")

        # Deterministic ranking
        assert [i["tmdb_id"] for i in res1["items"]] == [i["tmdb_id"] for i in res2["items"]]
        assert res1["fallback_used"] is False

        titles = [item["title"] for item in res1["items"]]
        assert titles[0] == "Inception"
        assert titles[-1] == "Hereditary"
        assert res1["items"][0]["score"] > res1["items"][1]["score"] > res1["items"][-1]["score"]

        # Verify person:525 is counted in directors and NOT double-counted in actors
        inception = res1["items"][0]
        assert inception["dimension_scores"]["directors"] > 0
        assert inception["dimension_scores"]["actors"] == 0.0
        assert "Recommended because you enjoy" in inception["explanation"]
        assert "Christopher Nolan" in inception["explanation"]


def test_behavioural_and_explicit_blending_and_watched_exclusion_rewatch(db_app):
    with db_app.app_context():
        _seed_catalog()
        user_id = ObjectId()

        # User watched & loved Inception (27205) -> builds behavioural taste profile
        upsert_user_movie_state(
            user_id,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 2, "liked": True, "rating": 9.5},
        )
        taste_profile_service.recalculate_taste_profile(user_id)

        # Also add explicit preference for German language to boost Dark (TV)
        preference_service.create_or_replace_preferences(
            user_id,
            {"languages": {"positive": ["de"]}},
        )

        # Default excludes already-watched Inception
        default_recs = recommendation_service.get_recommendations(user_id, media_type="all")
        default_ids = {(i["media_type"], i["tmdb_id"]) for i in default_recs["items"]}
        assert ("movie", 27205) not in default_ids
        assert ("tv", 70523) in default_ids
        assert ("movie", 157336) in default_ids

        # Rewatch mode includes watched Inception with rewatch explanation
        rewatch_recs = recommendation_service.get_recommendations(
            user_id,
            media_type="movie",
            include_watched=True,
            rewatch_only=True,
        )
        assert [i["tmdb_id"] for i in rewatch_recs["items"]] == [27205]
        assert rewatch_recs["items"][0]["already_watched"] is True
        assert rewatch_recs["items"][0]["watch_count"] == 2
        assert "Worth a rewatch" in rewatch_recs["items"][0]["explanation"]


def test_media_filtering_pagination_and_duplicate_prevention(db_app):
    with db_app.app_context():
        _seed_catalog()
        user_id = ObjectId()

        tv_only = recommendation_service.get_recommendations(user_id, media_type="tv")
        assert all(item["media_type"] == "tv" for item in tv_only["items"])
        assert [item["tmdb_id"] for item in tv_only["items"]] == [70523]

        page1 = recommendation_service.get_recommendations(user_id, media_type="all", page=1, limit=2)
        page2 = recommendation_service.get_recommendations(user_id, media_type="all", page=2, limit=2)

        # Minimal Indie Film (99999) has no release_date and is conservatively excluded by release eligibility
        assert page1["pagination"]["total"] == 4
        assert page1["pagination"]["total_pages"] == 2
        assert page1["pagination"]["has_next"] is True
        assert page1["pagination"]["has_prev"] is False
        assert page2["pagination"]["has_prev"] is True

        keys1 = {(i["media_type"], i["tmdb_id"]) for i in page1["items"]}
        keys2 = {(i["media_type"], i["tmdb_id"]) for i in page2["items"]}
        assert len(keys1) == 2
        assert len(keys2) == 2
        assert keys1.isdisjoint(keys2)


def test_new_user_cold_start_empty_and_tmdb_fallback(db_app, monkeypatch):
    with db_app.app_context():
        user_id = ObjectId()

        # Empty catalog and no TMDB token -> clean empty result, no fabricated data
        empty_res = recommendation_service.get_recommendations(user_id, allow_tmdb_fallback=False)
        assert empty_res["items"] == []
        assert empty_res["fallback_used"] is True
        assert empty_res["pagination"]["total"] == 0

        # When TMDB token is present and catalog is empty, cold-start fetches trending & extracts features
        db_app.config["TMDB_ACCESS_TOKEN"] = "fake-token"
        monkeypatch.setattr(
            "app.services.recommendation_service.tmdb_service.get_trending",
            lambda **kwargs: {"results": [{"id": 603, "media_type": "movie"}]},
        )
        monkeypatch.setattr(
            "app.services.recommendation_service.movie_feature_service.extract_and_store_features",
            lambda tid, mtype: upsert_movie_feature(
                tid,
                mtype,
                feature_data={
                    "title": "The Matrix",
                    "release_year": 1999,
                    "release_date": "1999-01-01",
                    "original_language": "en",
                    "popularity": 140.0,
                    "vote_average": 8.2,
                    "genres": [{"id": 878, "name": "Science Fiction"}],
                    "normalized_tags": ["genre:science_fiction", "lang:en", "decade:1990s"],
                },
            ),
        )

        fallback_res = recommendation_service.get_recommendations(user_id, allow_tmdb_fallback=True)
        assert fallback_res["fallback_used"] is True
        assert len(fallback_res["items"]) == 1
        assert fallback_res["items"][0]["tmdb_id"] == 603
        assert "Popular trending title" in fallback_res["items"][0]["explanation"]


def test_recommendation_routes_auth_ownership_and_validation(db_app, monkeypatch):
    with db_app.app_context():
        _seed_catalog()

    client = db_app.test_client()
    assert client.get("/api/recommendations").status_code == 401
    assert client.get("/api/recommendations/rewatch").status_code == 401

    user_a, csrf_a = _login_user(
        client,
        monkeypatch,
        sub="rec-sub-a",
        email="rec-a@example.com",
        name="Rec User A",
    )

    # Set explicit preference via API
    pref_res = client.post(
        "/api/preferences",
        headers={"X-CSRF-Token": csrf_a},
        json={"genres": {"positive": ["Science Fiction"]}},
    )
    assert pref_res.status_code == 201

    rec_res = client.get("/api/recommendations?media_type=movie&page=1&limit=2")
    assert rec_res.status_code == 200
    rec_data = rec_res.get_json()["data"]["recommendations"]
    assert len(rec_data["items"]) == 2
    assert rec_data["items"][0]["tmdb_id"] in {27205, 157336}

    # Invalid filter rejected
    bad_res = client.get("/api/recommendations?media_type=podcast")
    assert bad_res.status_code == 400

    # User B cannot access User A's recommendations
    client_b = db_app.test_client()
    _login_user(
        client_b,
        monkeypatch,
        sub="rec-sub-b",
        email="rec-b@example.com",
        name="Rec User B",
    )
    assert client_b.get(f"/api/users/{user_a['id']}/recommendations").status_code == 403
    assert client.get(f"/api/users/{user_a['id']}/recommendations").status_code == 200
