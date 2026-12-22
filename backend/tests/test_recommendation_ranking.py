"""Tests for Phase 3, Sub-phase 3.3: Ranking, Diversification, Novelty, and Quality."""

from __future__ import annotations

from bson import ObjectId

from app.models import upsert_movie_feature, upsert_user_movie_state
from app.services import preference_service, recommendation_service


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


def _seed_concentrated_catalog() -> None:
    # Franchise cluster: 3 John Wick films with identical director, lead actor, and genres
    for tid, title, pop in (
        (245891, "John Wick", 150.0),
        (324552, "John Wick: Chapter 2", 145.0),
        (458156, "John Wick: Chapter 3 - Parabellum", 140.0),
    ):
        upsert_movie_feature(
            tid,
            "movie",
            feature_data={
                "title": title,
                "release_year": 2014,
                "release_date": "2014-01-01",
                "original_language": "en",
                "popularity": pop,
                "vote_average": 7.4,
                "genres": [{"id": 28, "name": "Action"}, {"id": 53, "name": "Thriller"}],
                "themes": ["revenge"],
                "storytelling_patterns": ["sequel_franchise"],
                "tone": ["intense"],
                "directors": [{"id": 40644, "name": "Chad Stahelski"}],
                "cast": [{"id": 6384, "name": "Keanu Reeves"}],
                "normalized_tags": [
                    "genre:action",
                    "genre:thriller",
                    "theme:revenge",
                    "tone:intense",
                    "person:40644",
                    "person:6384",
                    "lang:en",
                    "decade:2010s",
                ],
            },
        )

    # Distinct high-relevance thriller/sci-fi with different director & cast, lesser-known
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

    # Hyper-popular weak match (Comedy, different taste)
    upsert_movie_feature(
        777001,
        "movie",
        feature_data={
            "title": "Mega Blockbuster Comedy",
            "release_year": 2022,
            "release_date": "2022-01-01",
            "original_language": "en",
            "popularity": 900.0,
            "vote_average": 7.0,
            "genres": [{"id": 35, "name": "Comedy"}],
            "normalized_tags": ["genre:comedy", "lang:en", "decade:2020s"],
        },
    )

    # Low-popularity IRRELEVANT title (should get novelty_score == 0.0)
    upsert_movie_feature(
        777002,
        "movie",
        feature_data={
            "title": "Obscure Irrelevant Documentary",
            "release_year": 2005,
            "release_date": "2005-01-01",
            "original_language": "fr",
            "popularity": 2.0,
            "vote_average": 6.5,
            "genres": [{"id": 99, "name": "Documentary"}],
            "normalized_tags": ["genre:documentary", "lang:fr", "decade:2000s"],
        },
    )

    # Relevant TV show for mixed-media balance
    upsert_movie_feature(
        62560,
        "tv",
        feature_data={
            "title": "Mr. Robot",
            "release_year": 2015,
            "release_date": "2015-01-01",
            "original_language": "en",
            "popularity": 70.0,
            "vote_average": 8.2,
            "genres": [{"id": 18, "name": "Drama"}, {"id": 53, "name": "Thriller"}],
            "themes": ["psychological"],
            "tone": ["dark", "suspenseful"],
            "directors": [{"id": 90003, "name": "Sam Esmail"}],
            "cast": [{"id": 17838, "name": "Rami Malek"}],
            "normalized_tags": [
                "genre:drama",
                "genre:thriller",
                "theme:psychological",
                "tone:dark",
                "tone:suspenseful",
                "person:90003",
                "person:17838",
                "lang:en",
                "decade:2010s",
            ],
        },
    )


def test_franchise_director_and_genre_diversification(db_app):
    with db_app.app_context():
        _seed_concentrated_catalog()
        user_id = ObjectId()
        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Action", "Thriller", "Science Fiction"]},
                "themes": {"positive": ["Revenge", "Psychological"]},
                "directors": {"positive": [{"id": 40644, "name": "Chad Stahelski"}]},
                "actors": {"positive": [{"id": 6384, "name": "Keanu Reeves"}]},
            },
        )

        # Without diversification (0.0), all 3 John Wick franchise entries cluster in top 3
        undiversified = recommendation_service.get_recommendations(
            user_id,
            media_type="movie",
            diversity_strength=0.0,
        )
        top3_undiv = [i["title"] for i in undiversified["items"][:3]]
        assert all(title.startswith("John Wick") for title in top3_undiv)

        # With diversification (0.8), Coherence breaks up the John Wick franchise streak
        diversified = recommendation_service.get_recommendations(
            user_id,
            media_type="movie",
            diversity_strength=0.8,
        )
        top3_div = [i["title"] for i in diversified["items"][:3]]
        assert "Coherence" in top3_div
        assert not all(title.startswith("John Wick") for title in top3_div)

        # Original relevance score is preserved
        for item in diversified["items"]:
            assert "relevance_score" in item
            assert item["relevance_score"] == item["content_score"]
            assert "ranking_details" in item


def test_novelty_promotes_relevant_discoveries_without_promoting_irrelevant_or_popularity_bias(db_app):
    with db_app.app_context():
        _seed_concentrated_catalog()
        user_id = ObjectId()
        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Thriller", "Science Fiction"]},
                "themes": {"positive": ["Psychological"]},
            },
        )

        res = recommendation_service.get_recommendations(
            user_id,
            media_type="movie",
            novelty_strength=0.35,
        )
        by_id = {item["tmdb_id"]: item for item in res["items"]}

        # Lesser-known relevant Coherence gets positive novelty_score & beats hyper-popular Comedy
        assert by_id[181808]["novelty_score"] > 0.3
        titles = [item["title"] for item in res["items"]]
        assert titles.index("Coherence") < titles.index("Mega Blockbuster Comedy")

        # Irrelevant low-popularity Documentary gets 0.0 novelty and ranks last
        assert by_id[777002]["novelty_score"] == 0.0
        assert titles[-1] == "Obscure Irrelevant Documentary"


def test_combined_movie_tv_balance_determinism_pagination_and_small_pools(db_app):
    with db_app.app_context():
        _seed_concentrated_catalog()
        user_id = ObjectId()
        preference_service.create_or_replace_preferences(
            user_id,
            {"genres": {"positive": ["Thriller"]}, "themes": {"positive": ["Psychological"]}},
        )

        full = recommendation_service.get_recommendations(user_id, media_type="all", limit=10)
        full_repeat = recommendation_service.get_recommendations(user_id, media_type="all", limit=10)
        assert [i["tmdb_id"] for i in full["items"]] == [i["tmdb_id"] for i in full_repeat["items"]]

        # TV show Mr. Robot appears near the top alongside movies
        top4_media = {i["media_type"] for i in full["items"][:4]}
        assert top4_media == {"movie", "tv"}

        # Pagination slices the diversified full ranking cleanly
        p1 = recommendation_service.get_recommendations(user_id, media_type="all", page=1, limit=3)
        p2 = recommendation_service.get_recommendations(user_id, media_type="all", page=2, limit=3)
        assert [i["tmdb_id"] for i in p1["items"] + p2["items"]] == [i["tmdb_id"] for i in full["items"][:6]]

        # Watched exclusion & rewatch preserved
        upsert_user_movie_state(
            user_id,
            181808,
            "movie",
            updates={"watched": True, "watch_count": 1},
        )
        without_watched = recommendation_service.get_recommendations(user_id, media_type="movie")
        assert 181808 not in [i["tmdb_id"] for i in without_watched["items"]]

        rewatch = recommendation_service.get_recommendations(
            user_id,
            media_type="movie",
            include_watched=True,
            rewatch_only=True,
        )
        assert [i["tmdb_id"] for i in rewatch["items"]] == [181808]


def test_small_pool_missing_metadata_and_route_validation(db_app, monkeypatch):
    with db_app.app_context():
        # Single incomplete item pool without release_date is conservatively excluded
        upsert_movie_feature(
            888001,
            "movie",
            feature_data={"title": "Sparse Title"},
        )
        user_id = ObjectId()
        res_unreleased = recommendation_service.get_recommendations(user_id, allow_tmdb_fallback=False)
        assert len(res_unreleased["items"]) == 0

        # Once release_date is established, sparse metadata still ranks safely
        upsert_movie_feature(
            888001,
            "movie",
            feature_data={"title": "Sparse Title", "release_date": "2020-01-01"},
        )
        res = recommendation_service.get_recommendations(user_id, allow_tmdb_fallback=False)
        assert len(res["items"]) == 1
        assert res["items"][0]["tmdb_id"] == 888001
        assert res["items"][0]["diversity_penalty"] == 0.0

    client = db_app.test_client()
    _login_user(client, monkeypatch, sub="rank-sub", email="rank@example.com", name="Rank User")

    ok = client.get("/api/recommendations?diversity_strength=0.5&novelty_strength=0.2")
    assert ok.status_code == 200
    rec = ok.get_json()["data"]["recommendations"]
    assert rec["ranking_strategy"]["diversity_strength"] == 0.5
    assert rec["ranking_strategy"]["novelty_weight"] == 0.2

    bad_div = client.get("/api/recommendations?diversity_strength=1.5")
    assert bad_div.status_code == 400
    bad_nov = client.get("/api/recommendations?novelty_strength=-0.1")
    assert bad_nov.status_code == 400
