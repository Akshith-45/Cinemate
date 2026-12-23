"""Regression tests for Part A (TV series support) & Part B (Upcoming movies accuracy)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.movie_cache_model import upsert_cache_entry
from app.models.movie_feature_model import upsert_movie_feature
from app.services import relationship_service, recommendation_service, tmdb_service
from tests.test_stage1_communication import _login


def test_part_a_intelligent_search_supports_tv_all_and_movie_modes(db_app, db_client, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"

    monkeypatch.setattr(
        tmdb_service,
        "search_tv",
        lambda **kw: {
            "page": 1,
            "total_pages": 1,
            "total_results": 2,
            "results": [
                {"id": 1399, "name": "Game of Thrones", "first_air_date": "2011-04-17", "popularity": 200.0},
                {"id": 66732, "name": "Stranger Things", "first_air_date": "2016-07-15", "popularity": 180.0},
            ],
        },
    )
    monkeypatch.setattr(
        tmdb_service,
        "search_multi",
        lambda **kw: {
            "page": 1,
            "total_pages": 1,
            "total_results": 3,
            "results": [
                {"id": 124364, "media_type": "tv", "name": "FROM", "first_air_date": "2022-02-20"},
                {"id": 27205, "media_type": "movie", "title": "Inception", "release_date": "2010-07-16"},
                {"id": 999, "media_type": "person", "name": "Random Person"},
            ],
        },
    )
    monkeypatch.setattr(
        tmdb_service,
        "search_movies",
        lambda **kw: {
            "page": 1,
            "total_pages": 1,
            "total_results": 1,
            "results": [
                {"id": 27205, "title": "Inception", "release_date": "2010-07-16"},
            ],
        },
    )
    monkeypatch.setattr(tmdb_service, "get_movie_details", lambda *a, **kw: {"id": 27205})

    tv_res = db_client.get("/api/movies/search/intelligent?query=Game+of+Thrones&media_type=tv")
    assert tv_res.status_code == 200
    tv_items = tv_res.get_json()["data"]["results"]
    assert len(tv_items) == 2
    assert all(item["media_type"] == "tv" for item in tv_items)
    assert tv_items[0]["id"] == 1399

    all_res = db_client.get("/api/movies/search/intelligent?query=From&media_type=all")
    assert all_res.status_code == 200
    all_items = all_res.get_json()["data"]["results"]
    assert [item["media_type"] for item in all_items] == ["tv", "movie"]
    assert all_items[0]["id"] == 124364

    mv_res = db_client.get("/api/movies/search/intelligent?query=Inception&media_type=movie")
    assert mv_res.status_code == 200
    mv_items = mv_res.get_json()["data"]["results"]
    assert len(mv_items) == 1
    assert mv_items[0]["media_type"] == "movie"
    assert mv_items[0]["id"] == 27205


def test_part_a_tv_candidate_loading_is_independent_of_movies(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"

    with db_app.app_context():
        # Populate 30 movies in movie_features and ZERO TV shows
        for i in range(30):
            upsert_movie_feature(
                1000 + i,
                "movie",
                feature_data={
                    "tmdb_id": 1000 + i,
                    "media_type": "movie",
                    "title": f"Movie {i}",
                    "release_date": "2020-01-01",
                    "genres": [{"id": 18, "name": "Drama"}],
                    "popularity": 50.0,
                    "vote_average": 7.5,
                },
            )

        called_endpoints = []
        monkeypatch.setattr(
            tmdb_service,
            "get_trending",
            lambda media_type="movie", **kw: (
                called_endpoints.append(f"trending:{media_type}"),
                {"results": [{"id": 1399, "name": "Game of Thrones", "media_type": "tv"}]}
                if media_type == "tv"
                else {"results": []},
            )[1],
        )
        monkeypatch.setattr(
            tmdb_service,
            "get_popular_tv",
            lambda **kw: (
                called_endpoints.append("popular:tv"),
                {"results": [{"id": 66732, "name": "Stranger Things", "media_type": "tv"}]},
            )[1],
        )
        monkeypatch.setattr(
            "app.services.recommendation_service.movie_feature_service.extract_and_store_features",
            lambda tid, mtype: upsert_movie_feature(
                int(tid),
                mtype,
                feature_data={
                    "tmdb_id": int(tid),
                    "media_type": mtype,
                    "title": "Game of Thrones" if int(tid) == 1399 else "Stranger Things",
                    "release_date": "2011-04-17",
                    "genres": [{"id": 18, "name": "Drama"}],
                    "popularity": 100.0,
                    "vote_average": 8.5,
                },
            ),
        )

        all_cands = recommendation_service._load_candidate_features(
            media_type="all", pool_limit=40, allow_tmdb_fallback=True
        )
        assert "trending:tv" in called_endpoints
        assert "popular:tv" in called_endpoints
        assert any(c["media_type"] == "tv" and c["tmdb_id"] == 1399 for c in all_cands)
        assert any(c["media_type"] == "movie" for c in all_cands)


def test_part_a_similar_tv_preserves_tv_media_type(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"

    monkeypatch.setattr(
        tmdb_service,
        "get_tv_details",
        lambda tid, **kw: {
            "id": 1399,
            "name": "Game of Thrones",
            "first_air_date": "2011-04-17",
            "original_language": "en",
            "genres": [{"id": 18, "name": "Drama"}, {"id": 10765, "name": "Sci-Fi & Fantasy"}],
            "credits": {"cast": [], "crew": []},
            "keywords": {"results": []},
            "similar": {
                "results": [
                    {
                        "id": 66732,
                        "name": "Stranger Things",
                        "first_air_date": "2016-07-15",
                        "original_language": "en",
                        "genre_ids": [18, 10765],
                        "popularity": 150.0,
                        "vote_average": 8.5,
                    }
                ]
            },
            "recommendations": {"results": []},
        },
    )

    with db_app.app_context():
        res = relationship_service.get_intelligent_similar_movies(1399, "tv", per_section_limit=6)
        assert res["target"]["media_type"] == "tv"
        assert len(res["items"]) >= 1
        assert res["items"][0]["media_type"] == "tv"
        assert res["items"][0]["tmdb_id"] == 66732


def test_part_b_upcoming_movies_excludes_already_released_and_stale_cache(db_app, db_client, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"
    future_date = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()

    with db_app.app_context():
        # Simulate stale cached /movie/upcoming containing already-released Frankenstein (2025-10-17)
        cache_key = tmdb_service.build_cache_key(
            "/movie/upcoming",
            tmdb_service.normalize_query_params({"page": 1, "language": "en-US", "region": "IN"}),
        )
        upsert_cache_entry(
            cache_key=cache_key,
            endpoint="/movie/upcoming",
            query_params={"page": 1, "language": "en-US", "region": "IN"},
            response_data={
                "page": 1,
                "results": [
                    {"id": 1062722, "title": "Frankenstein", "release_date": "2025-10-17"},
                    {"id": 999001, "title": "Missing Date Movie"},
                    {"id": 999002, "title": "Future Blockbuster", "release_date": future_date},
                ],
            },
            ttl_seconds=3600,
        )

    res = db_client.get("/api/movies/upcoming")
    assert res.status_code == 200
    items = res.get_json()["data"]["results"]
    assert [m["id"] for m in items] == [999002]
    assert items[0]["title"] == "Future Blockbuster"

    # Saved user country preference (GB) still works
    c_gb, u_gb, h_gb = _login(db_app, monkeypatch, sub="s-gb-up", email="gbup@example.com", name="GB User")
    c_gb.put("/api/users/profile", json={"preferred_country": "GB"}, headers=h_gb)
    seen_regions = []
    monkeypatch.setattr(
        tmdb_service,
        "_fetch_tmdb",
        lambda ep, params=None, **kw: (
            seen_regions.append((params or {}).get("region")),
            {"page": 1, "results": [{"id": 999003, "title": "GB Future", "release_date": future_date}]},
        )[1],
    )
    gb_res = c_gb.get("/api/movies/upcoming")
    assert gb_res.status_code == 200
    assert seen_regions[-1] == "GB"
    assert [m["id"] for m in gb_res.get_json()["data"]["results"]] == [999003]



def test_authenticated_personalized_tv_movie_and_mixed_recommendations(db_app, monkeypatch):
    from bson import ObjectId
    from app.extensions import mongo
    from app.models.user_movie_state_model import USER_MOVIE_STATES_COLLECTION

    c_tv, u_tv, h_tv = _login(db_app, monkeypatch, sub="s-tv-rec", email="tvrec@example.com", name="TV Fan")

    with db_app.app_context():
        upsert_movie_feature(
            1399,
            "tv",
            feature_data={
                "tmdb_id": 1399,
                "media_type": "tv",
                "title": "Game of Thrones",
                "release_date": "2011-04-17",
                "original_language": "en",
                "genres": [{"id": 18, "name": "Drama"}, {"id": 10765, "name": "Sci-Fi & Fantasy"}],
                "normalized_tags": ["genre:drama", "genre:sci_fi_&_fantasy", "lang:en"],
                "popularity": 200.0,
                "vote_average": 8.5,
            },
        )
        upsert_movie_feature(
            66732,
            "tv",
            feature_data={
                "tmdb_id": 66732,
                "media_type": "tv",
                "title": "Stranger Things",
                "release_date": "2016-07-15",
                "original_language": "en",
                "genres": [{"id": 18, "name": "Drama"}, {"id": 10765, "name": "Sci-Fi & Fantasy"}],
                "normalized_tags": ["genre:drama", "genre:sci_fi_&_fantasy", "lang:en"],
                "popularity": 180.0,
                "vote_average": 8.5,
            },
        )
        upsert_movie_feature(
            27205,
            "movie",
            feature_data={
                "tmdb_id": 27205,
                "media_type": "movie",
                "title": "Inception",
                "release_date": "2010-07-16",
                "original_language": "en",
                "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 28, "name": "Action"}],
                "normalized_tags": ["genre:science_fiction", "genre:action", "lang:en"],
                "popularity": 160.0,
                "vote_average": 8.4,
            },
        )
        now = datetime.now(timezone.utc)
        mongo.get_db()[USER_MOVIE_STATES_COLLECTION].insert_one(
            {
                "user_id": ObjectId(u_tv["id"]),
                "tmdb_id": 1399,
                "media_type": "tv",
                "watched": True,
                "watch_count": 1,
                "rating": 9,
                "in_watchlist": False,
                "liked": True,
                "created_at": now,
                "updated_at": now,
            }
        )

    rec_tv = c_tv.get("/api/recommendations?media_type=tv")
    assert rec_tv.status_code == 200
    tv_items = rec_tv.get_json()["data"]["recommendations"]["items"]
    assert all(item["media_type"] == "tv" for item in tv_items)
    assert any(item["tmdb_id"] == 66732 for item in tv_items)
    assert all(item["tmdb_id"] != 1399 for item in tv_items)

    rec_all = c_tv.get("/api/recommendations?media_type=all")
    assert rec_all.status_code == 200
    all_items = rec_all.get_json()["data"]["recommendations"]["items"]
    assert any(item["media_type"] == "tv" and item["tmdb_id"] == 66732 for item in all_items)
    assert any(item["media_type"] == "movie" and item["tmdb_id"] == 27205 for item in all_items)
    assert all((item["media_type"], item["tmdb_id"]) != ("tv", 1399) for item in all_items)


def test_tv_season_details_endpoint_validation_caching_and_failures(db_app, monkeypatch):
    from app.services import tmdb_service
    from app.utils.errors import NotFoundError

    tmdb_calls = []

    def fake_execute(endpoint, params, settings):
        tmdb_calls.append((endpoint, params))
        if endpoint == "/tv/1399/season/1":
            return {
                "id": 3624,
                "name": "Season 1",
                "season_number": 1,
                "air_date": "2011-04-17",
                "overview": "Trouble is brewing in the Seven Kingdoms of Westeros.",
                "episodes": [
                    {
                        "id": 63056,
                        "episode_number": 1,
                        "name": "Winter Is Coming",
                        "air_date": "2011-04-17",
                        "runtime": 62,
                        "still_path": "/winter.jpg",
                        "overview": "Jon Arryn dies.",
                    }
                ],
            }
        if endpoint == "/tv/1399/season/0":
            return {
                "id": 3627,
                "name": "Specials",
                "season_number": 0,
                "episodes": [
                    {
                        "id": 99001,
                        "episode_number": 1,
                        "name": "Inside Game of Thrones",
                        "air_date": "2011-04-03",
                        "overview": "Making of Season 1.",
                    }
                ],
            }
        if endpoint == "/tv/66732/season/1":
            return {
                "id": 77680,
                "name": "Season 1",
                "season_number": 1,
                "air_date": "2016-07-15",
                "episodes": [
                    {
                        "id": 1198665,
                        "episode_number": 1,
                        "name": "Chapter One: The Vanishing of Will Byers",
                        "air_date": "2016-07-15",
                        "runtime": 47,
                        "still_path": "/will.jpg",
                        "overview": "Will disappears in Hawkins.",
                    }
                ],
            }
        if endpoint == "/tv/1399/season/99":
            raise NotFoundError(message="Requested resource was not found on TMDB.")
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(tmdb_service, "_execute_tmdb_http_with_retries", fake_execute)
    db_app.config["TMDB_ACCESS_TOKEN"] = "test-tmdb-token"
    client = db_app.test_client()

    # Valid Game of Thrones Season 1 -> 200 and cached on 2nd call
    r1 = client.get("/api/tv/1399/seasons/1")
    assert r1.status_code == 200
    d1 = r1.get_json()["data"]
    assert d1["season_number"] == 1
    assert d1["episodes"][0]["name"] == "Winter Is Coming"
    assert len(tmdb_calls) == 1

    r1_cached = client.get("/api/tv/1399/seasons/1")
    assert r1_cached.status_code == 200
    assert len(tmdb_calls) == 1

    # Valid Specials (Season 0)
    r0 = client.get("/api/tv/1399/seasons/0")
    assert r0.status_code == 200
    assert r0.get_json()["data"]["name"] == "Specials"

    # Valid second TV series (Stranger Things 66732)
    r_st = client.get("/api/tv/66732/seasons/1")
    assert r_st.status_code == 200
    assert r_st.get_json()["data"]["episodes"][0]["name"] == "Chapter One: The Vanishing of Will Byers"

    # Invalid season numbers & TMDB IDs -> 400
    assert client.get("/api/tv/1399/seasons/-1").status_code == 400
    assert client.get("/api/tv/1399/seasons/abc").status_code == 400
    assert client.get("/api/tv/1399/seasons/201").status_code == 400
    assert client.get("/api/tv/invalid/seasons/1").status_code == 400

    # TMDB failure propagates cleanly
    r_fail = client.get("/api/tv/1399/seasons/99")
    assert r_fail.status_code == 404


def test_discover_language_filter_movies_tv_and_intelligent_search(client, monkeypatch):
    from app.services import tmdb_service

    captured_calls = []

    def fake_fetch_tmdb(endpoint, params=None, **kwargs):
        captured_calls.append((endpoint, dict(params or {})))
        if endpoint == "/discover/movie":
            return {
                "page": 1,
                "total_pages": 1,
                "results": [{"id": 101, "title": "RRR", "original_language": "te"}],
            }
        if endpoint == "/discover/tv":
            return {
                "page": 1,
                "total_pages": 1,
                "results": [{"id": 202, "name": "Mirzapur", "original_language": "hi"}],
            }
        if endpoint == "/search/tv":
            return {
                "page": 1,
                "total_pages": 1,
                "results": [
                    {"id": 301, "name": "Hindi Show", "original_language": "hi"},
                    {"id": 302, "name": "English Show", "original_language": "en"},
                ],
            }
        return {"page": 1, "total_pages": 1, "results": []}

    monkeypatch.setattr(tmdb_service, "_fetch_tmdb", fake_fetch_tmdb)

    # 1. Movie discover with with_original_language + genre + min_vote_average
    res_mv = client.get("/api/movies/discover?with_original_language=te&genre_ids=28&min_vote_average=7")
    assert res_mv.status_code == 200
    assert captured_calls[-1][0] == "/discover/movie"
    assert captured_calls[-1][1]["with_original_language"] == "te"
    assert captured_calls[-1][1]["with_genres"] == "28"
    assert captured_calls[-1][1]["vote_average.gte"] == 7.0

    # 2. TV discover with with_original_language + min_vote_average
    res_tv = client.get("/api/tv/discover?with_original_language=hi&min_vote_average=8")
    assert res_tv.status_code == 200
    assert captured_calls[-1][0] == "/discover/tv"
    assert captured_calls[-1][1]["with_original_language"] == "hi"
    assert captured_calls[-1][1]["vote_average.gte"] == 8.0

    # 3. Intelligent TV search combined with with_original_language filters results
    res_search = client.get("/api/movies/search/intelligent?query=show&media_type=tv&with_original_language=hi")
    assert res_search.status_code == 200
    items = res_search.get_json()["data"]["results"]
    assert [item["id"] for item in items] == [301]

    # 4. Invalid language code rejected cleanly
    bad_res = client.get("/api/movies/discover?with_original_language=123")
    assert bad_res.status_code == 400
