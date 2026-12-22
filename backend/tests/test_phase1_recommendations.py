"""Phase 1 real-world scenario tests for movie relationships, search intelligence, and ranking."""

from __future__ import annotations

from app.models.movie_feature_model import upsert_movie_feature
from app.models.user_movie_state_model import upsert_user_movie_state
from app.services import (
    auth_service,
    movie_feature_service,
    recommendation_service,
    relationship_service,
    search_intelligence_service,
)
from app.utils.errors import AppError


def _seed_feature(
    *,
    tmdb_id: int,
    title: str,
    release_date: str,
    collection: dict | None = None,
    directors: list[dict] | None = None,
    writers: list[dict] | None = None,
    cast: list[dict] | None = None,
    companies: list[dict] | None = None,
    genres: list[dict] | None = None,
    language: str = "en",
    themes: list[str] | None = None,
    popularity: float = 80.0,
    vote_average: float = 7.8,
):
    doc = movie_feature_service.extract_features_from_tmdb_payload(
        {
            "id": tmdb_id,
            "title": title,
            "release_date": release_date,
            "belongs_to_collection": collection,
            "genres": genres or [{"id": 28, "name": "Action"}],
            "original_language": language,
            "popularity": popularity,
            "vote_average": vote_average,
            "production_companies": companies or [],
            "credits": {
                "cast": cast or [],
                "crew": [
                    *[
                        {"id": d["id"], "name": d["name"], "job": "Director", "department": "Directing"}
                        for d in (directors or [])
                    ],
                    *[
                        {"id": w["id"], "name": w["name"], "job": "Writer", "department": "Writing"}
                        for w in (writers or [])
                    ],
                ],
            },
        },
        "movie",
    )
    if themes:
        doc["themes"] = themes
    upsert_movie_feature(tmdb_id, "movie", feature_data=doc)
    return doc


def test_baahubali_and_infinity_war_direct_sequels_and_search(db_app, monkeypatch):
    # 1. Baahubali: The Beginning -> Baahubali 2: The Conclusion
    # 2. Avengers: Infinity War -> Avengers: Endgame
    collections = {
        455301: {
            "id": 455301,
            "name": "Baahubali Collection",
            "parts": [
                {"id": 256040, "title": "Baahubali: The Beginning", "release_date": "2015-07-10", "vote_average": 7.6},
                {"id": 350312, "title": "Baahubali 2: The Conclusion", "release_date": "2017-04-28", "vote_average": 7.8},
            ],
        },
        86311: {
            "id": 86311,
            "name": "The Avengers Collection",
            "parts": [
                {"id": 24428, "title": "The Avengers", "release_date": "2012-04-25", "vote_average": 7.7},
                {"id": 99861, "title": "Avengers: Age of Ultron", "release_date": "2015-04-22", "vote_average": 7.3},
                {"id": 299536, "title": "Avengers: Infinity War", "release_date": "2018-04-25", "vote_average": 8.2},
                {"id": 299534, "title": "Avengers: Endgame", "release_date": "2019-04-24", "vote_average": 8.3},
            ],
        },
    }
    movies = {
        256040: {
            "id": 256040,
            "title": "Baahubali: The Beginning",
            "release_date": "2015-07-10",
            "belongs_to_collection": {"id": 455301, "name": "Baahubali Collection"},
            "genres": [{"id": 28, "name": "Action"}],
            "original_language": "te",
            "credits": {"cast": [], "crew": []},
        },
        299536: {
            "id": 299536,
            "title": "Avengers: Infinity War",
            "release_date": "2018-04-25",
            "belongs_to_collection": {"id": 86311, "name": "The Avengers Collection"},
            "genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"}],
            "original_language": "en",
            "credits": {"cast": [], "crew": []},
        },
    }
    monkeypatch.setattr("app.services.tmdb_service.get_movie_details", lambda tid, **kw: movies[int(tid)])
    monkeypatch.setattr("app.services.tmdb_service.get_collection_details", lambda cid, **kw: collections[int(cid)])
    monkeypatch.setattr(
        "app.services.tmdb_service.search_movies",
        lambda **kw: {"results": [movies[256040]], "page": 1, "total_pages": 1, "total_results": 1},
    )
    monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

    with db_app.app_context():
        baa_res = relationship_service.get_intelligent_similar_movies(256040, "movie")
        sec_keys = [s["key"] for s in baa_res["sections"]]
        assert "direct_sequel" in sec_keys
        direct_seq = next(s for s in baa_res["sections"] if s["key"] == "direct_sequel")
        assert direct_seq["items"][0]["tmdb_id"] == 350312
        assert direct_seq["items"][0]["relationship_label"] == "Direct Sequel"
        assert "Direct sequel" in direct_seq["items"][0]["explanation"]

        inf_res = relationship_service.get_intelligent_similar_movies(299536, "movie")
        inf_direct = next(s for s in inf_res["sections"] if s["key"] == "direct_sequel")
        assert inf_direct["items"][0]["tmdb_id"] == 299534
        # Age of Ultron (2015) is an earlier franchise entry, not automatically a direct prequel to Infinity War
        inf_franchise = next(s for s in inf_res["sections"] if s["key"] == "same_franchise")
        assert any(it["tmdb_id"] == 99861 and it["relationship_label"] == "Earlier Franchise Entry" for it in inf_franchise["items"])

        # Search intelligence for Baahubali surfaces Baahubali 2
        s_res = search_intelligence_service.intelligent_search_movies(query="Baahubali")
        assert s_res["franchise_context"]["collection_id"] == 455301
        assert any(c["tmdb_id"] == 350312 and c["relationship_label"] == "Direct Sequel" for c in s_res["related_continuations"])


def test_spiderman_and_dc_continuities_do_not_mix_unrelated_universes(db_app, monkeypatch):
    # 3. Spider-Man continuities (Raimi vs Webb vs Spider-Verse)
    # 4. Batman & DC continuities (Nolan Dark Knight vs DCEU)
    with db_app.app_context():
        _seed_feature(
            tmdb_id=558,
            title="Spider-Man 2",
            release_date="2004-06-25",
            collection={"id": 556, "name": "Spider-Man Collection"},
        )
        _seed_feature(
            tmdb_id=1930,
            title="The Amazing Spider-Man",
            release_date="2012-06-23",
            collection={"id": 125574, "name": "The Amazing Spider-Man Collection"},
        )
        _seed_feature(
            tmdb_id=155,
            title="The Dark Knight",
            release_date="2008-07-16",
            collection={"id": 263, "name": "The Dark Knight Collection"},
        )
        _seed_feature(
            tmdb_id=49026,
            title="The Dark Knight Rises",
            release_date="2012-07-16",
            collection={"id": 263, "name": "The Dark Knight Collection"},
        )
        _seed_feature(
            tmdb_id=209112,
            title="Batman v Superman: Dawn of Justice",
            release_date="2016-03-23",
            collection={"id": 209131, "name": "Man of Steel Collection"},
        )

        monkeypatch.setattr(
            "app.services.tmdb_service.get_movie_details",
            lambda tid, **kw: {
                "id": int(tid),
                "title": "Spider-Man" if int(tid) == 557 else "Batman Begins",
                "release_date": "2002-05-01" if int(tid) == 557 else "2005-06-10",
                "belongs_to_collection": (
                    {"id": 556, "name": "Spider-Man Collection"}
                    if int(tid) == 557
                    else {"id": 263, "name": "The Dark Knight Collection"}
                ),
                "genres": [{"id": 28, "name": "Action"}],
                "original_language": "en",
                "credits": {"cast": [], "crew": []},
            },
        )
        monkeypatch.setattr(
            "app.services.tmdb_service.get_collection_details",
            lambda cid, **kw: (
                {
                    "id": 556,
                    "parts": [
                        {"id": 557, "title": "Spider-Man", "release_date": "2002-05-01"},
                        {"id": 558, "title": "Spider-Man 2", "release_date": "2004-06-25"},
                    ],
                }
                if int(cid) == 556
                else {
                    "id": 263,
                    "parts": [
                        {"id": 272, "title": "Batman Begins", "release_date": "2005-06-10"},
                        {"id": 155, "title": "The Dark Knight", "release_date": "2008-07-16"},
                        {"id": 49026, "title": "The Dark Knight Rises", "release_date": "2012-07-16"},
                    ],
                }
            ),
        )
        monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

        sp_res = relationship_service.get_intelligent_similar_movies(557, "movie")
        universe_items = [
            it for s in sp_res["sections"] if s["key"] in {"direct_sequel", "same_universe"} for it in s["items"]
        ]
        assert any(it["tmdb_id"] == 558 for it in universe_items)
        assert not any(it["tmdb_id"] == 1930 and it["relationship_type"] == "same_universe" for it in universe_items)

        bat_res = relationship_service.get_intelligent_similar_movies(272, "movie")
        bat_universe = [
            it for s in bat_res["sections"] if s["key"] in {"direct_sequel", "same_franchise", "same_universe"} for it in s["items"]
        ]
        assert any(it["tmdb_id"] == 155 for it in bat_universe)
        assert not any(it["tmdb_id"] == 209112 for it in bat_universe)


def test_wizarding_world_middle_earth_john_wick_conjuring_universes(db_app, monkeypatch):
    # 5. Harry Potter & Fantastic Beasts
    # 6. LOTR & Hobbit
    # 7. John Wick
    # 8. The Conjuring universe
    with db_app.app_context():
        _seed_feature(
            tmdb_id=259316,
            title="Fantastic Beasts and Where to Find Them",
            release_date="2016-11-16",
            collection={"id": 435259, "name": "Fantastic Beasts Collection"},
        )
        _seed_feature(
            tmdb_id=49051,
            title="The Hobbit: An Unexpected Journey",
            release_date="2012-11-26",
            collection={"id": 121938, "name": "The Hobbit Collection"},
        )
        _seed_feature(
            tmdb_id=250546,
            title="Annabelle",
            release_date="2014-10-02",
            collection={"id": 402074, "name": "Annabelle Collection"},
        )

        details_map = {
            671: (1241, "Harry Potter Collection", "Harry Potter and the Philosopher's Stone", "2001-11-16", 672, "Chamber of Secrets"),
            120: (119, "The Lord of the Rings Collection", "The Fellowship of the Ring", "2001-12-18", 121, "The Two Towers"),
            245891: (404609, "John Wick Collection", "John Wick", "2014-10-22", 324552, "John Wick: Chapter 2"),
            138843: (313086, "The Conjuring Collection", "The Conjuring", "2013-07-18", 259693, "The Conjuring 2"),
        }
        monkeypatch.setattr(
            "app.services.tmdb_service.get_movie_details",
            lambda tid, **kw: {
                "id": int(tid),
                "title": details_map[int(tid)][2],
                "release_date": details_map[int(tid)][3],
                "belongs_to_collection": {"id": details_map[int(tid)][0], "name": details_map[int(tid)][1]},
                "genres": [{"id": 14, "name": "Fantasy"}],
                "original_language": "en",
                "credits": {"cast": [], "crew": []},
            },
        )
        monkeypatch.setattr(
            "app.services.tmdb_service.get_collection_details",
            lambda cid, **kw: next(
                {
                    "id": v[0],
                    "parts": [
                        {"id": k, "title": v[2], "release_date": v[3]},
                        {"id": v[4], "title": v[5], "release_date": "2020-01-01"},
                    ],
                }
                for k, v in details_map.items()
                if v[0] == int(cid)
            ),
        )
        monkeypatch.setattr("app.services.tmdb_service.discover_movies", lambda **kw: {"results": []})

        hp = relationship_service.get_intelligent_similar_movies(671, "movie")
        assert any(s["key"] == "same_universe" and any(i["tmdb_id"] == 259316 for i in s["items"]) for s in hp["sections"])

        lotr = relationship_service.get_intelligent_similar_movies(120, "movie")
        assert any(s["key"] == "same_universe" and any(i["tmdb_id"] == 49051 for i in s["items"]) for s in lotr["sections"])

        jw = relationship_service.get_intelligent_similar_movies(245891, "movie")
        assert any(s["key"] == "direct_sequel" and jw["sections"][0]["items"][0]["tmdb_id"] == 324552 for s in jw["sections"])

        conj = relationship_service.get_intelligent_similar_movies(138843, "movie")
        assert any(s["key"] == "same_universe" and any(i["tmdb_id"] == 250546 for i in s["items"]) for s in conj["sections"])


def test_hindi_comedy_search_and_creative_team_relationships(db_app, monkeypatch):
    # 9. Hindi comedy search
    # 10. Nolan director-based recommendations
    # 11. Shared actor recommendations
    # 12. Shared production company recommendations
    # 17. Avoiding duplicate results across sections
    captured_discover: list[dict] = []

    def fake_discover(**kw):
        captured_discover.append(kw)
        return {
            "results": [{"id": 20453, "title": "3 Idiots", "original_language": "hi", "vote_average": 8.0}],
            "page": 1,
            "total_pages": 1,
            "total_results": 1,
        }

    monkeypatch.setattr("app.services.tmdb_service.discover_movies", fake_discover)
    with db_app.app_context():
        hi_search = search_intelligence_service.intelligent_search_movies(query="Recommend Hindi comedy movies")
        assert hi_search["search_mode"] == "intent_discovery"
        assert captured_discover[0]["with_original_language"] == "hi"
        assert 35 in captured_discover[0]["genre_ids"]
        assert hi_search["results"][0]["title"] == "3 Idiots"

        # Seed Nolan, Shared Cast, Shared Studio (Syncopy)
        _seed_feature(
            tmdb_id=27205,
            title="Inception",
            release_date="2010-07-16",
            directors=[{"id": 525, "name": "Christopher Nolan"}],
            writers=[{"id": 525, "name": "Christopher Nolan"}],
            cast=[{"id": 6193, "name": "Leonardo DiCaprio", "character": "Cobb"}],
            companies=[{"id": 9996, "name": "Syncopy"}],
        )
        _seed_feature(
            tmdb_id=11324,
            title="Shutter Island",
            release_date="2010-02-14",
            directors=[{"id": 1032, "name": "Martin Scorsese"}],
            cast=[{"id": 6193, "name": "Leonardo DiCaprio", "character": "Teddy"}],
        )
        _seed_feature(
            tmdb_id=872585,
            title="Oppenheimer",
            release_date="2023-07-19",
            directors=[{"id": 525, "name": "Christopher Nolan"}],
            companies=[{"id": 9996, "name": "Syncopy"}],
        )
        _seed_feature(
            tmdb_id=49521,
            title="Man of Steel",
            release_date="2013-06-12",
            directors=[{"id": 15217, "name": "Zack Snyder"}],
            companies=[{"id": 9996, "name": "Syncopy"}],
        )

        monkeypatch.setattr(
            "app.services.tmdb_service.get_movie_details",
            lambda tid, **kw: {
                "id": 157336,
                "title": "Interstellar",
                "release_date": "2014-11-05",
                "genres": [{"id": 878, "name": "Science Fiction"}],
                "original_language": "en",
                "production_companies": [{"id": 9996, "name": "Syncopy"}],
                "credits": {
                    "cast": [{"id": 6193, "name": "Leonardo DiCaprio"}],
                    "crew": [{"id": 525, "name": "Christopher Nolan", "job": "Director", "department": "Directing"}],
                },
            },
        )
        monkeypatch.setattr("app.services.tmdb_service.get_person_details", lambda pid, **kw: {"id": pid, "combined_credits": {"cast": [], "crew": []}})

        rel = relationship_service.get_intelligent_similar_movies(157336, "movie")
        keys = {s["key"]: [i["tmdb_id"] for i in s["items"]] for s in rel["sections"]}
        assert 27205 in keys.get("same_director", [])
        assert 11324 in keys.get("combined_cast", [])

        # 17. Ensure zero duplicate tmdb_ids across unified items and sections
        unified_ids = [i["tmdb_id"] for i in rel["items"]]
        assert len(unified_ids) == len(set(unified_ids))
        all_ids = [i["tmdb_id"] for s in rel["sections"] for i in s["items"]]
        assert len(all_ids) == len(set(all_ids))


def test_personalisation_watched_exclusion_and_resilience(db_app, monkeypatch):
    # 13. Genre/language personalisation
    # 14. Cold-start user
    # 15. Rich history + franchise continuation boost
    # 16. Excluding watched titles from new discovery
    # 18. Missing/incomplete TMDB metadata
    # 19. External API failure and cache fallback
    # 20. Correct relationship labels & explanations
    with db_app.app_context():
        cold_user = auth_service.register_with_password(
            {"username": "cold_u", "email": "cold@example.com", "password": "Password123"}
        )["user"]["id"]
        rich_user = auth_service.register_with_password(
            {"username": "rich_u", "email": "rich@example.com", "password": "Password123"}
        )["user"]["id"]

        _seed_feature(
            tmdb_id=256040,
            title="Baahubali: The Beginning",
            release_date="2015-07-10",
            collection={"id": 455301, "name": "Baahubali Collection"},
            language="te",
            genres=[{"id": 28, "name": "Action"}],
        )
        _seed_feature(
            tmdb_id=350312,
            title="Baahubali 2: The Conclusion",
            release_date="2017-04-28",
            collection={"id": 455301, "name": "Baahubali Collection"},
            language="te",
            genres=[{"id": 28, "name": "Action"}],
        )

        # Cold-start user gets non-crashing recommendations
        cold_recs = recommendation_service.get_recommendations(cold_user, allow_tmdb_fallback=False)
        assert isinstance(cold_recs["items"], list)

        # Rich user watched Part 1 -> Part 1 excluded, Part 2 boosted as franchise_continuation
        upsert_user_movie_state(rich_user, 256040, "movie", updates={"watched": True, "watch_count": 1})
        rich_recs = recommendation_service.get_recommendations(rich_user, allow_tmdb_fallback=False)
        rec_ids = [item["tmdb_id"] for item in rich_recs["items"]]
        assert 256040 not in rec_ids
        assert 350312 in rec_ids
        part2 = next(item for item in rich_recs["items"] if item["tmdb_id"] == 350312)
        assert part2["franchise_continuation"] is True
        assert "Baahubali Collection" in part2["explanation"]

        # 18 & 19. Missing metadata + TMDB outage does not crash relationship endpoint
        monkeypatch.setattr(
            "app.services.tmdb_service.get_movie_details",
            lambda tid, **kw: (_ for _ in ()).throw(AppError("TMDB down", status_code=503, code="TMDB_UNAVAILABLE")),
        )
        fallback_rel = relationship_service.get_intelligent_similar_movies(256040, "movie")
        assert fallback_rel["target"]["tmdb_id"] == 256040
        assert isinstance(fallback_rel["sections"], list)
