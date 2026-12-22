"""Unified recommendation feed & advanced relationship intelligence tests."""

from __future__ import annotations

from app.models.movie_feature_model import upsert_movie_feature
from app.services import movie_feature_service, relationship_service


def _seed(
    *,
    tmdb_id: int,
    title: str,
    release_date: str = "2018-01-01",
    collection: dict | None = None,
    directors: list[dict] | None = None,
    cast: list[dict] | None = None,
    genres: list[dict] | None = None,
    language: str = "en",
    vote_average: float = 7.5,
    popularity: float = 50.0,
):
    doc = movie_feature_service.extract_features_from_tmdb_payload(
        {
            "id": tmdb_id,
            "title": title,
            "release_date": release_date,
            "belongs_to_collection": collection,
            "genres": genres or [{"id": 28, "name": "Action"}],
            "original_language": language,
            "vote_average": vote_average,
            "popularity": popularity,
            "credits": {
                "cast": cast or [],
                "crew": [
                    {"id": d["id"], "name": d["name"], "job": "Director", "department": "Directing"}
                    for d in (directors or [])
                ],
            },
        },
        "movie",
    )
    upsert_movie_feature(tmdb_id, "movie", feature_data=doc)
    return doc


def test_unified_feed_strict_seven_tier_priority_and_prequel_sequel_nuance(db_app, monkeypatch):
    """Verify strict 7-tier order and prequel/sequel vs earlier/later franchise entry."""
    collections = {
        86311: {
            "id": 86311,
            "name": "The Avengers Collection",
            "parts": [
                {"id": 24428, "title": "The Avengers", "release_date": "2012-04-25", "vote_average": 8.1},
                {"id": 99861, "title": "Avengers: Age of Ultron", "release_date": "2015-04-22", "vote_average": 7.3},
                {"id": 299536, "title": "Avengers: Infinity War", "release_date": "2018-04-25", "vote_average": 8.2},
                {"id": 299534, "title": "Avengers: Endgame", "release_date": "2019-04-24", "vote_average": 8.3},
                {"id": 1003596, "title": "Avengers: Doomsday", "release_date": "2026-12-15", "vote_average": 6.6},
            ],
        },
        455301: {
            "id": 455301,
            "name": "Baahubali Collection",
            "parts": [
                {"id": 256040, "title": "Baahubali: The Beginning", "release_date": "2015-07-10", "vote_average": 7.6},
                {"id": 350312, "title": "Baahubali 2: The Conclusion", "release_date": "2017-04-28", "vote_average": 7.8},
            ],
        },
    }
    movies = {
        299534: {
            "id": 299534,
            "title": "Avengers: Endgame",
            "release_date": "2019-04-24",
            "belongs_to_collection": {"id": 86311, "name": "The Avengers Collection"},
            "genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"}],
            "original_language": "en",
            "credits": {
                "cast": [
                    {"id": 3223, "name": "Robert Downey Jr.", "character": "Tony Stark / Iron Man", "order": 0},
                    {"id": 16828, "name": "Chris Evans", "character": "Steve Rogers / Captain America", "order": 1},
                    {"id": 1245, "name": "Scarlett Johansson", "character": "Natasha Romanoff / Black Widow", "order": 2},
                ],
                "crew": [
                    {"id": 19271, "name": "Anthony Russo", "job": "Director", "department": "Directing"},
                    {"id": 19272, "name": "Joe Russo", "job": "Director", "department": "Directing"},
                ],
            },
        },
        350312: {
            "id": 350312,
            "title": "Baahubali 2: The Conclusion",
            "release_date": "2017-04-28",
            "belongs_to_collection": {"id": 455301, "name": "Baahubali Collection"},
            "genres": [{"id": 28, "name": "Action"}, {"id": 14, "name": "Fantasy"}],
            "original_language": "te",
            "credits": {"cast": [], "crew": []},
        },
    }
    person_credits = {
        19271: {
            "id": 19271,
            "combined_credits": {
                "crew": [
                    {"id": 100402, "title": "Captain America: The Winter Soldier", "release_date": "2014-03-20", "media_type": "movie", "job": "Director", "department": "Directing", "vote_average": 7.7, "vote_count": 18000},
                ],
            },
        },
        19272: {
            "id": 19272,
            "combined_credits": {
                "crew": [
                    # Valid co-directed movie
                    {"id": 100402, "title": "Captain America: The Winter Soldier", "release_date": "2014-03-20", "media_type": "movie", "job": "Director", "department": "Directing", "vote_average": 7.7, "vote_count": 18000},
                    # Producer credit only -> MUST be excluded from Same Director
                    {"id": 545611, "title": "Extraction", "release_date": "2020-04-24", "media_type": "movie", "job": "Producer", "department": "Production", "vote_average": 7.3, "vote_count": 5000},
                    # TV episode directing credit -> MUST be excluded for movie target
                    {"id": 18347, "name": "Community", "first_air_date": "2009-09-17", "media_type": "tv", "job": "Director", "department": "Directing", "vote_average": 8.0, "vote_count": 1500},
                    # Obscure low-vote short -> MUST be excluded
                    {"id": 999901, "title": "The Kiss", "release_date": "2000-01-01", "media_type": "movie", "job": "Director", "department": "Directing", "vote_average": 0.0, "vote_count": 1, "popularity": 0.5},
                ],
            },
        },
        3223: {
            "id": 3223,
            "combined_credits": {
                "cast": [
                    # Same fictional character outside Avengers collection -> related_characters
                    {"id": 900100, "title": "Iron Man Crossover Special", "release_date": "2018-01-01", "media_type": "movie", "character": "Tony Stark / Iron Man", "vote_average": 7.4, "vote_count": 500},
                    # Different character, only 1 lead actor -> combined_cast
                    {"id": 872585, "title": "Oppenheimer", "release_date": "2023-07-19", "media_type": "movie", "character": "Lewis Strauss", "vote_average": 8.1, "vote_count": 9000},
                    # Shares 3 leads with Endgame (Chef-like ensemble)
                    {"id": 212778, "title": "Chef", "release_date": "2014-05-08", "media_type": "movie", "character": "Marvin", "vote_average": 7.1, "vote_count": 3000},
                ],
            },
        },
        16828: {
            "id": 16828,
            "combined_credits": {
                "cast": [
                    {"id": 212778, "title": "Chef", "release_date": "2014-05-08", "media_type": "movie", "character": "Supporting", "vote_average": 7.1, "vote_count": 3000},
                ],
            },
        },
        1245: {
            "id": 1245,
            "combined_credits": {
                "cast": [
                    {"id": 212778, "title": "Chef", "release_date": "2014-05-08", "media_type": "movie", "character": "Molly", "vote_average": 7.1, "vote_count": 3000},
                ],
            },
        },
    }

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", lambda tid, **kw: movies[int(tid)])
    monkeypatch.setattr("app.services.tmdb_service.get_collection_details", lambda cid, **kw: collections[int(cid)])
    monkeypatch.setattr(
        "app.services.tmdb_service.get_person_details",
        lambda pid, **kw: person_credits.get(int(pid), {"id": pid, "combined_credits": {"cast": [], "crew": []}}),
    )
    monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

    with db_app.app_context():
        # Baahubali 2 -> Baahubali 1 is Prequel
        baa2 = relationship_service.get_intelligent_similar_movies(350312, "movie")
        assert baa2["items"][0]["tmdb_id"] == 256040
        assert baa2["items"][0]["relationship_type"] == "prequel"

        # Endgame -> Infinity War (prequel), Age of Ultron (Earlier Franchise Entry), Doomsday (Later Franchise Entry)
        endgame = relationship_service.get_intelligent_similar_movies(299534, "movie")
        items = endgame["items"]
        by_id = {it["tmdb_id"]: it for it in items}

        assert by_id[299536]["relationship_type"] == "prequel"
        assert by_id[99861]["relationship_label"] == "Earlier Franchise Entry"
        assert by_id[1003596]["relationship_label"] == "Later Franchise Entry"

        # Character match vs different character
        assert by_id[900100]["relationship_type"] == "related_characters"
        assert by_id[872585]["relationship_type"] == "combined_cast"

        # Director credit accuracy: multi-director supported, TV/producer/short excluded
        assert by_id[100402]["relationship_type"] == "same_director"
        assert "Anthony Russo & Joe Russo" in by_id[100402]["explanation"]
        assert 545611 not in by_id
        assert 18347 not in by_id
        assert 999901 not in by_id

        # Combined cast scoring: 3 shared cast (Chef) ranks above 1 shared lead (Oppenheimer)
        cast_items = [it for it in items if it["relationship_type"] == "combined_cast"]
        assert [it["tmdb_id"] for it in cast_items[:2]] == [212778, 872585]
        assert "3 Shared Cast" in by_id[212778]["relationship_label"]

        # Strict 7-tier priority order preserved across entire unified list
        priorities = [relationship_service.SECTION_META[it["relationship_type"]]["priority"] for it in items]
        assert priorities == sorted(priorities)
        assert len(items) == len({(it["media_type"], it["tmdb_id"]) for it in items})


def test_same_language_telugu_fantasy_and_hindi_comedy_filtering(db_app, monkeypatch):
    """Same-language recommendations require genre/theme alignment, never random same-language titles."""
    with db_app.app_context():
        _seed(
            tmdb_id=26889,
            title="Magadheera",
            release_date="2009-07-31",
            language="te",
            genres=[{"id": 28, "name": "Action"}, {"id": 14, "name": "Fantasy"}],
            vote_average=7.7,
        )
        _seed(
            tmdb_id=990001,
            title="Unrelated Telugu Documentary",
            release_date="2020-01-01",
            language="te",
            genres=[{"id": 99, "name": "Documentary"}],
            vote_average=7.9,
        )
        _seed(
            tmdb_id=20453,
            title="3 Idiots",
            release_date="2009-12-23",
            language="hi",
            genres=[{"id": 35, "name": "Comedy"}, {"id": 18, "name": "Drama"}],
            vote_average=8.0,
        )

        movies = {
            256040: {
                "id": 256040,
                "title": "Baahubali: The Beginning",
                "release_date": "2015-07-10",
                "genres": [{"id": 28, "name": "Action"}, {"id": 14, "name": "Fantasy"}],
                "original_language": "te",
                "credits": {"cast": [], "crew": []},
            },
            496243: {
                "id": 496243,
                "title": "Hera Pheri",
                "release_date": "2000-03-31",
                "genres": [{"id": 35, "name": "Comedy"}],
                "original_language": "hi",
                "credits": {"cast": [], "crew": []},
            },
        }
        monkeypatch.setattr("app.services.tmdb_service.get_movie_details", lambda tid, **kw: movies[int(tid)])
        monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

        baa = relationship_service.get_intelligent_similar_movies(256040, "movie")
        baa_ids = [it["tmdb_id"] for it in baa["items"]]
        assert 26889 in baa_ids
        assert 990001 not in baa_ids
        mag = next(it for it in baa["items"] if it["tmdb_id"] == 26889)
        assert mag["relationship_type"] == "same_language"
        assert "Telugu" in mag["relationship_label"]

        hera = relationship_service.get_intelligent_similar_movies(496243, "movie")
        assert any(it["tmdb_id"] == 20453 and it["relationship_type"] == "same_language" for it in hera["items"])


def test_combined_cast_excludes_single_minor_actor_and_handles_incomplete_credits(db_app, monkeypatch):
    """Single minor actor (>2 billing) is excluded; missing/incomplete credits do not crash."""
    with db_app.app_context():
        _seed(
            tmdb_id=777001,
            title="Minor Cast Only Film",
            cast=[{"id": 9005, "name": "Minor Actor", "character": "Guard", "order": 0}],
        )
        monkeypatch.setattr(
            "app.services.tmdb_service.get_movie_details",
            lambda tid, **kw: {
                "id": int(tid),
                "title": "Target With Incomplete Credits",
                "genres": [],
                "original_language": "",
                "credits": {
                    "cast": [
                        {"id": 9001, "name": "Lead A", "order": 0},
                        {"id": 9002, "name": "Lead B", "order": 1},
                        {"id": 9003, "name": "Lead C", "order": 2},
                        {"id": 9005, "name": "Minor Actor", "order": 4},
                    ],
                    "crew": [],
                },
            },
        )
        monkeypatch.setattr(
            "app.services.tmdb_service.get_person_details",
            lambda pid, **kw: {"id": pid, "combined_credits": {"cast": [], "crew": []}},
        )
        monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

        res = relationship_service.get_intelligent_similar_movies(888001, "movie")
        assert all(it["tmdb_id"] != 777001 for it in res["items"])


def test_result_level_cache_avoids_repeat_tmdb_calls_and_preserves_user_state(db_app, monkeypatch):
    """Result cache serves warm unified feed with 0 TMDB calls while overlaying user watched state."""
    from app.models.user_movie_state_model import upsert_user_movie_state
    from app.services import auth_service

    tmdb_calls = {"movie": 0, "collection": 0}

    def fake_movie(tid, **kw):
        tmdb_calls["movie"] += 1
        return {
            "id": 256040,
            "title": "Baahubali: The Beginning",
            "release_date": "2015-07-10",
            "belongs_to_collection": {"id": 455301, "name": "Baahubali Collection"},
            "genres": [{"id": 28, "name": "Action"}],
            "original_language": "te",
            "credits": {"cast": [], "crew": []},
        }

    def fake_collection(cid, **kw):
        tmdb_calls["collection"] += 1
        return {
            "id": 455301,
            "name": "Baahubali Collection",
            "parts": [
                {"id": 256040, "title": "Baahubali: The Beginning", "release_date": "2015-07-10", "vote_average": 7.6},
                {"id": 350312, "title": "Baahubali 2: The Conclusion", "release_date": "2017-04-28", "vote_average": 7.8},
            ],
        }

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", fake_movie)
    monkeypatch.setattr("app.services.tmdb_service.get_collection_details", fake_collection)
    monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

    with db_app.app_context():
        user_id = auth_service.register_with_password(
            {"username": "cache_u", "email": "cacheu@example.com", "password": "Password123"}
        )["user"]["id"]

        first = relationship_service.get_intelligent_similar_movies(256040, "movie", user_id=user_id, use_cache=True)
        assert first["items"][0]["tmdb_id"] == 350312
        assert first["items"][0]["is_watched"] is False
        assert tmdb_calls["movie"] == 1
        assert tmdb_calls["collection"] == 1

        # Mark sequel watched, then call again with cache enabled -> 0 new TMDB calls, updated is_watched
        upsert_user_movie_state(user_id, 350312, "movie", updates={"watched": True, "watch_count": 1})
        second = relationship_service.get_intelligent_similar_movies(256040, "movie", user_id=user_id, use_cache=True)
        assert tmdb_calls["movie"] == 1
        assert tmdb_calls["collection"] == 1
        assert second["items"][0]["tmdb_id"] == 350312
        assert second["items"][0]["is_watched"] is True


def test_dune_part_three_prioritises_franchise_then_director_and_cast_above_same_language(db_app, monkeypatch):
    """Dune: Part Three must prioritise Dune 1 & 2, then director/cast, never generic English sequel matches."""
    with db_app.app_context():
        _seed(
            tmdb_id=299536,
            title="Avengers: Infinity War",
            release_date="2018-04-27",
            language="en",
            genres=[{"id": 878, "name": "Science Fiction"}, {"id": 28, "name": "Action"}],
            collection={"id": 86311, "name": "The Avengers Collection"},
            vote_average=8.2,
        )
        _seed(
            tmdb_id=121,
            title="The Lord of the Rings: The Two Towers",
            release_date="2002-12-18",
            language="en",
            genres=[{"id": 12, "name": "Adventure"}, {"id": 14, "name": "Fantasy"}],
            collection={"id": 119, "name": "The Lord of the Rings Collection"},
            vote_average=8.4,
        )

    def fake_movie(mid, **kw):
        assert int(mid) == 1170608
        return {
            "id": 1170608,
            "title": "Dune: Part Three",
            "release_date": "2026-12-15",
            "original_language": "en",
            "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 12, "name": "Adventure"}],
            "belongs_to_collection": {"id": 726871, "name": "Dune Collection"},
            "keywords": {"keywords": [{"name": "sequel"}]},
            "credits": {
                "crew": [{"id": 137427, "name": "Denis Villeneuve", "job": "Director", "department": "Directing"}],
                "cast": [
                    {"id": 1190668, "name": "Timothee Chalamet", "character": "Paul Atreides", "order": 0},
                    {"id": 505710, "name": "Zendaya", "character": "Chani", "order": 1},
                ],
            },
        }

    def fake_collection(cid, **kw):
        assert int(cid) == 726871
        return {
            "id": 726871,
            "name": "Dune Collection",
            "parts": [
                {"id": 438631, "title": "Dune", "release_date": "2021-10-22", "vote_average": 7.8},
                {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-03-01", "vote_average": 8.2},
                {"id": 1170608, "title": "Dune: Part Three", "release_date": "2026-12-15", "vote_average": 7.5},
            ],
        }

    def fake_person(pid, **kw):
        pid = int(pid)
        if pid == 137427:
            return {
                "id": 137427,
                "combined_credits": {
                    "crew": [
                        {
                            "id": 146233,
                            "media_type": "movie",
                            "title": "Prisoners",
                            "release_date": "2013-09-18",
                            "job": "Director",
                            "department": "Directing",
                            "vote_average": 8.1,
                        }
                    ]
                },
            }
        if pid == 1190668:
            return {
                "id": 1190668,
                "combined_credits": {
                    "cast": [
                        {
                            "id": 398818,
                            "media_type": "movie",
                            "title": "Call Me by Your Name",
                            "release_date": "2017-10-27",
                            "character": "Elio Perlman",
                            "order": 0,
                            "vote_average": 8.1,
                            "vote_count": 12000,
                        }
                    ]
                },
            }
        return {"id": pid, "combined_credits": {"cast": [], "crew": []}}

    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", fake_movie)
    monkeypatch.setattr("app.services.tmdb_service.get_collection_details", fake_collection)
    monkeypatch.setattr("app.services.tmdb_service.get_person_details", fake_person)
    monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

    with db_app.app_context():
        res = relationship_service.get_intelligent_similar_movies(1170608, "movie")
        items = res["items"]
        ids = [it["tmdb_id"] for it in items]

        # Franchise entries first
        assert ids[:2] == [693134, 438631]
        assert items[0]["relationship_label"] == "Earlier Installment"
        assert items[1]["relationship_label"] == "Earlier Franchise Entry"

        # Same director & combined cast rank above same_language
        assert ids.index(146233) < ids.index(398818)
        # Avengers: Infinity War & LOTR: Two Towers should NOT match solely via sequel_franchise pattern
        assert 299536 not in ids
        assert 121 not in ids
        assert all("sequel franchise themes" not in (it.get("explanation") or "").lower() for it in items)
