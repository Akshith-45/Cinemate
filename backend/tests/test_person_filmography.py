"""Regression tests for content-type-aware People filmography ranking."""

from __future__ import annotations

from app.services.person_filmography_service import (
    build_person_filmography,
    classify_credit_tier,
)


def test_rdj_style_actor_ranks_feature_films_and_scripted_tv_above_talk_shows_and_awards():
    raw_person = {
        "id": 3223,
        "name": "Robert Downey Jr.",
        "known_for_department": "Acting",
        "combined_credits": {
            "cast": [
                {
                    "id": 59941,
                    "media_type": "tv",
                    "name": "The Tonight Show Starring Jimmy Fallon",
                    "genre_ids": [35, 10767],
                    "character": "Self - Guest",
                    "popularity": 850.0,
                    "vote_count": 320,
                    "episode_count": 6,
                    "first_air_date": "2014-02-17",
                },
                {
                    "id": 2224,
                    "media_type": "tv",
                    "name": "The Daily Show",
                    "genre_ids": [10763, 35],
                    "character": "Self",
                    "popularity": 600.0,
                    "vote_count": 500,
                    "episode_count": 3,
                    "first_air_date": "1996-07-22",
                },
                {
                    "id": 990001,
                    "media_type": "movie",
                    "title": "The 96th Academy Awards",
                    "genre_ids": [],
                    "character": "Self - Winner",
                    "popularity": 400.0,
                    "vote_count": 40,
                    "release_date": "2024-03-10",
                },
                {
                    "id": 880001,
                    "media_type": "movie",
                    "title": "Sr.",
                    "genre_ids": [99],
                    "character": "Self",
                    "popularity": 22.0,
                    "vote_count": 120,
                    "release_date": "2022-12-02",
                },
                {
                    "id": 1726,
                    "media_type": "movie",
                    "title": "Iron Man",
                    "genre_ids": [28, 878, 12],
                    "character": "Tony Stark / Iron Man",
                    "order": 0,
                    "popularity": 95.0,
                    "vote_count": 26000,
                    "release_date": "2008-04-30",
                },
                {
                    "id": 872585,
                    "media_type": "movie",
                    "title": "Oppenheimer",
                    "genre_ids": [18, 36],
                    "character": "Lewis Strauss",
                    "order": 2,
                    "popularity": 120.0,
                    "vote_count": 9000,
                    "release_date": "2023-07-19",
                },
                {
                    "id": 211641,
                    "media_type": "tv",
                    "name": "The Sympathizer",
                    "genre_ids": [18, 10768],
                    "character": "Claude / Niko / Ned Godwin",
                    "order": 1,
                    "popularity": 45.0,
                    "vote_count": 350,
                    "episode_count": 7,
                    "first_air_date": "2024-04-14",
                },
                {
                    "id": 1003596,
                    "media_type": "movie",
                    "title": "Avengers: Doomsday",
                    "genre_ids": [878, 28],
                    "character": "Victor von Doom",
                    "order": 0,
                    "popularity": 500.0,
                    "vote_count": 0,
                    "release_date": "2099-12-18",
                },
            ],
            "crew": [],
        },
    }

    result = build_person_filmography(raw_person, today_iso="2026-12-24")

    # All 8 acting credits preserved (no destructive deletion)
    assert len(result["acting_credits"]) == 8

    acting_titles = [c.get("title") or c.get("name") for c in result["acting_credits"]]
    # Tier order: Feature films -> Scripted TV -> Documentaries -> Talk/News -> Award ceremonies
    assert acting_titles.index("Iron Man") < acting_titles.index("The Sympathizer")
    assert acting_titles.index("Oppenheimer") < acting_titles.index("The Sympathizer")
    assert acting_titles.index("The Sympathizer") < acting_titles.index("Sr.")
    assert acting_titles.index("Sr.") < acting_titles.index("The Tonight Show Starring Jimmy Fallon")
    assert acting_titles.index("The Tonight Show Starring Jimmy Fallon") < acting_titles.index("The 96th Academy Awards")

    # Known For prioritizes released feature films and scripted TV over talk shows & upcoming
    known_titles = [c.get("title") or c.get("name") for c in result["known_for"]]
    assert known_titles[0] == "Iron Man"
    assert known_titles[1] == "Oppenheimer"
    assert known_titles.index("The Sympathizer") < known_titles.index("The Tonight Show Starring Jimmy Fallon")
    assert "Avengers: Doomsday" not in known_titles

    # Upcoming separated cleanly
    assert [c.get("title") for c in result["upcoming_projects"]] == ["Avengers: Doomsday"]


def test_tv_actor_and_guest_talk_show_classification():
    # Genuine scripted TV series with media_type=tv must remain Tier 1 (never confused with talk shows)
    scripted_tv = {
        "id": 1396,
        "media_type": "tv",
        "name": "Breaking Bad",
        "genre_ids": [18, 80],
        "character": "Walter White",
        "order": 0,
        "episode_count": 62,
        "popularity": 180.0,
        "vote_count": 14000,
        "first_air_date": "2008-01-20",
    }
    guest_spot = {
        "id": 9991,
        "media_type": "tv",
        "name": "Another Drama",
        "genre_ids": [18],
        "character": "Waiter",
        "order": 14,
        "episode_count": 1,
        "popularity": 60.0,
        "vote_count": 120,
        "first_air_date": "2005-05-01",
    }
    talk_show = {
        "id": 1220,
        "media_type": "tv",
        "name": "The Graham Norton Show",
        "genre_ids": [35, 10767],
        "character": "Self - Guest",
        "popularity": 950.0,
        "vote_count": 250,
        "episode_count": 2,
        "first_air_date": "2007-02-22",
    }
    assert classify_credit_tier(scripted_tv) == 1
    assert classify_credit_tier(talk_show) == 3

    res = build_person_filmography(
        {
            "id": 17419,
            "name": "Bryan Cranston",
            "known_for_department": "Acting",
            "combined_credits": {"cast": [talk_show, guest_spot, scripted_tv], "crew": []},
        },
        today_iso="2026-12-24",
    )
    names = [c.get("name") for c in res["acting_credits"]]
    assert names == ["Breaking Bad", "Another Drama", "The Graham Norton Show"]


def test_director_with_acting_credits_and_duplicate_deduplication(db_app, monkeypatch):
    # Director with both acting cameo and directing credits + duplicate credit IDs
    raw = {
        "id": 525,
        "name": "Christopher Nolan",
        "known_for_department": "Directing",
        "combined_credits": {
            "cast": [
                {
                    "id": 7001,
                    "media_type": "movie",
                    "title": "Minor Cameo Film",
                    "genre_ids": [18],
                    "character": "Party Guest (uncredited)",
                    "order": 25,
                    "popularity": 20.0,
                    "vote_count": 100,
                    "release_date": "2010-01-01",
                },
                {
                    "id": 7001,
                    "media_type": "movie",
                    "title": "Minor Cameo Film",
                    "genre_ids": [18],
                    "character": "Party Guest",
                    "order": 25,
                    "popularity": 20.0,
                    "vote_count": 100,
                    "release_date": "2010-01-01",
                },
            ],
            "crew": [
                {
                    "id": 27205,
                    "media_type": "movie",
                    "title": "Inception",
                    "job": "Director",
                    "department": "Directing",
                    "genre_ids": [28, 878, 12],
                    "popularity": 110.0,
                    "vote_count": 36000,
                    "release_date": "2010-07-15",
                },
                {
                    "id": 27205,
                    "media_type": "movie",
                    "title": "Inception",
                    "job": "Writer",
                    "department": "Writing",
                    "genre_ids": [28, 878, 12],
                    "popularity": 110.0,
                    "vote_count": 36000,
                    "release_date": "2010-07-15",
                },
            ],
        },
    }

    monkeypatch.setattr("app.services.tmdb_service.get_person_details", lambda pid, language="en-US": raw)
    client = db_app.test_client()
    res = client.get("/api/people/525")
    assert res.status_code == 200
    data = res.get_json()["data"]

    assert [c["title"] for c in data["acting_credits"]] == ["Minor Cameo Film"]
    assert [c["title"] for c in data["directing_credits"]] == ["Inception"]
    assert data["known_for"][0]["title"] == "Inception"
