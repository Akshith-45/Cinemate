"""Platform-wide regression tests for metadata-driven TV recommendation eligibility & ranking."""

from __future__ import annotations

import pytest

from app.services import relationship_service
from app.services.tv_recommendation_service import (
    TV_GENRE_ACTION_ADVENTURE,
    TV_GENRE_ANIMATION,
    TV_GENRE_COMEDY,
    TV_GENRE_CRIME,
    TV_GENRE_DOCUMENTARY,
    TV_GENRE_DRAMA,
    TV_GENRE_MYSTERY,
    TV_GENRE_NEWS,
    TV_GENRE_REALITY,
    TV_GENRE_SCIFI_FANTASY,
    TV_GENRE_TALK,
    analyze_tv_source_identity,
    classify_tv_format,
    evaluate_and_score_tv_candidate,
)


@pytest.mark.parametrize(
    ("source_name", "source_genres", "source_overview", "good_cand", "bad_cand"),
    [
        (
            "Mystery Supernatural Series",
            [TV_GENRE_MYSTERY, TV_GENRE_SCIFI_FANTASY, TV_GENRE_DRAMA],
            "A small town uncovers supernatural disappearances and secret experiments.",
            {
                "id": 1001,
                "name": "Dark Investigations",
                "genre_ids": [TV_GENRE_MYSTERY, TV_GENRE_SCIFI_FANTASY, TV_GENRE_DRAMA],
                "overview": "Disappearances reveal supernatural time secrets in a quiet town.",
                "vote_average": 8.4,
                "vote_count": 3200,
                "popularity": 75.0,
                "original_language": "en",
            },
            {
                "id": 2001,
                "name": "The Tonight Show Starring Jimmy Fallon",
                "genre_ids": [TV_GENRE_COMEDY, TV_GENRE_TALK],
                "overview": "Late-night celebrity interviews and musical guests.",
                "vote_average": 6.1,
                "vote_count": 350,
                "popularity": 900.0,
                "original_language": "en",
            },
        ),
        (
            "Crime Thriller Series",
            [TV_GENRE_CRIME, TV_GENRE_DRAMA],
            "A chemistry teacher enters the cartel drug trade and faces detectives.",
            {
                "id": 1002,
                "name": "Cartel Counsel",
                "genre_ids": [TV_GENRE_CRIME, TV_GENRE_DRAMA],
                "overview": "A lawyer gets pulled into cartel investigations and crime.",
                "vote_average": 8.6,
                "vote_count": 4100,
                "popularity": 90.0,
                "original_language": "en",
            },
            {
                "id": 2002,
                "name": "The 96th Academy Awards",
                "genre_ids": [],
                "overview": "Annual film award ceremony honoring movies.",
                "vote_average": 7.0,
                "vote_count": 80,
                "popularity": 450.0,
                "original_language": "en",
            },
        ),
        (
            "Workplace Sitcom",
            [TV_GENRE_COMEDY],
            "Office coworkers navigate absurd daily workplace comedy.",
            {
                "id": 1003,
                "name": "City Parks Dept",
                "genre_ids": [TV_GENRE_COMEDY],
                "overview": "Public workers navigate absurd daily workplace comedy.",
                "vote_average": 8.1,
                "vote_count": 2500,
                "popularity": 68.0,
                "original_language": "en",
            },
            {
                "id": 2003,
                "name": "Evening World News",
                "genre_ids": [TV_GENRE_NEWS],
                "overview": "Daily broadcast news and political commentary.",
                "vote_average": 5.9,
                "vote_count": 90,
                "popularity": 500.0,
                "original_language": "en",
            },
        ),
        (
            "Epic Fantasy Adventure",
            [TV_GENRE_SCIFI_FANTASY, TV_GENRE_ACTION_ADVENTURE, TV_GENRE_DRAMA],
            "Noble houses battle for kingdoms, dragons, and ancient magic.",
            {
                "id": 1004,
                "name": "Realm of Dragons",
                "genre_ids": [TV_GENRE_SCIFI_FANTASY, TV_GENRE_ACTION_ADVENTURE, TV_GENRE_DRAMA],
                "overview": "Rival kingdoms and magic collide in an epic fantasy adventure.",
                "vote_average": 8.2,
                "vote_count": 5100,
                "popularity": 120.0,
                "original_language": "en",
            },
            {
                "id": 2004,
                "name": "Love Island Competition",
                "genre_ids": [TV_GENRE_REALITY],
                "overview": "Reality dating competition on a tropical island.",
                "vote_average": 6.4,
                "vote_count": 150,
                "popularity": 300.0,
                "original_language": "en",
            },
        ),
        (
            "Animated Action Series",
            [TV_GENRE_ANIMATION, TV_GENRE_ACTION_ADVENTURE, TV_GENRE_SCIFI_FANTASY],
            "Young heroes master elemental powers in an animated fantasy world.",
            {
                "id": 1005,
                "name": "Legend of Elements",
                "genre_ids": [TV_GENRE_ANIMATION, TV_GENRE_ACTION_ADVENTURE, TV_GENRE_SCIFI_FANTASY],
                "overview": "Animated heroes master elemental powers across warring nations.",
                "vote_average": 8.7,
                "vote_count": 3900,
                "popularity": 85.0,
                "original_language": "en",
            },
            {
                "id": 2005,
                "name": "Late Night with Seth Meyers",
                "genre_ids": [TV_GENRE_TALK, TV_GENRE_COMEDY],
                "overview": "Late-night talk show interviews.",
                "vote_average": 6.0,
                "vote_count": 180,
                "popularity": 400.0,
                "original_language": "en",
            },
        ),
        (
            "Nature Documentary Series",
            [TV_GENRE_DOCUMENTARY],
            "Wildlife ecosystems explored across oceans and mountains.",
            {
                "id": 1006,
                "name": "Oceans Untamed",
                "genre_ids": [TV_GENRE_DOCUMENTARY],
                "overview": "Wildlife ecosystems and ocean habitats explored in detail.",
                "vote_average": 8.5,
                "vote_count": 900,
                "popularity": 42.0,
                "original_language": "en",
            },
            {
                "id": 2006,
                "name": "Celebrity Roast Special",
                "genre_ids": [TV_GENRE_COMEDY],
                "overview": "Tribute and roast ceremony for television stars.",
                "vote_average": 6.2,
                "vote_count": 70,
                "popularity": 150.0,
                "original_language": "en",
            },
        ),
        (
            "Culinary Competition Series",
            [TV_GENRE_REALITY],
            "Chefs compete in timed culinary elimination challenges.",
            {
                "id": 1007,
                "name": "Master Bake Challenge",
                "genre_ids": [TV_GENRE_REALITY],
                "overview": "Bakers compete in timed culinary elimination challenges.",
                "vote_average": 7.8,
                "vote_count": 480,
                "popularity": 55.0,
                "original_language": "en",
            },
            {
                "id": 2007,
                "name": "Actors on Actors Interview",
                "genre_ids": [TV_GENRE_TALK],
                "overview": "One-on-one celebrity interviews.",
                "vote_average": 6.5,
                "vote_count": 50,
                "popularity": 200.0,
                "original_language": "en",
            },
        ),
    ],
)
def test_platform_wide_tv_eligibility_across_genres_and_formats(
    source_name, source_genres, source_overview, good_cand, bad_cand
):
    source = analyze_tv_source_identity(
        {"tmdb_id": 999, "title": source_name, "original_language": "en"},
        {
            "id": 999,
            "name": source_name,
            "genres": [{"id": g} for g in source_genres],
            "overview": source_overview,
            "original_language": "en",
        },
    )

    ok_good, score_good, _, _ = evaluate_and_score_tv_candidate(source, good_cand)
    assert ok_good is True
    assert score_good > 24.0

    ok_bad, _, _, _ = evaluate_and_score_tv_candidate(source, bad_cand)
    assert ok_bad is False


def test_intelligent_similar_tv_rejects_shared_talk_show_cast_and_never_pads_weak_slots(
    db_app, monkeypatch
):
    target_details = {
        "id": 50001,
        "name": "Mystery Manor",
        "original_language": "en",
        "first_air_date": "2020-05-01",
        "genres": [
            {"id": TV_GENRE_MYSTERY, "name": "Mystery"},
            {"id": TV_GENRE_DRAMA, "name": "Drama"},
        ],
        "overview": "Detectives investigate supernatural disappearances in a coastal town.",
        "keywords": {"results": [{"id": 1, "name": "supernatural"}, {"id": 2, "name": "detective"}]},
        "created_by": [{"id": 701, "name": "Creator One"}],
        "credits": {
            "cast": [
                {"id": 801, "name": "Lead Actor A", "order": 0, "character": "Detective Hale"},
                {"id": 802, "name": "Lead Actor B", "order": 1, "character": "Dr. Vance"},
            ],
            "crew": [],
        },
        "recommendations": {
            "results": [
                {
                    "id": 50002,
                    "name": "Shadow Harbor",
                    "first_air_date": "2021-06-15",
                    "genre_ids": [TV_GENRE_MYSTERY, TV_GENRE_DRAMA],
                    "overview": "Detectives uncover supernatural disappearances in a harbor town.",
                    "vote_average": 8.1,
                    "vote_count": 1200,
                    "popularity": 52.0,
                    "original_language": "en",
                },
                {
                    "id": 50003,
                    "name": "Jimmy Kimmel Live!",
                    "first_air_date": "2003-01-26",
                    "genre_ids": [TV_GENRE_COMEDY, TV_GENRE_TALK],
                    "overview": "Late-night talk show interviews.",
                    "vote_average": 6.0,
                    "vote_count": 400,
                    "popularity": 800.0,
                    "original_language": "en",
                },
            ]
        },
        "similar": {"results": []},
    }

    # Both Lead Actor A & Lead Actor B appeared as guests on The Tonight Show (must be excluded!)
    shared_talk_credit = {
        "id": 59941,
        "media_type": "tv",
        "name": "The Tonight Show Starring Jimmy Fallon",
        "genre_ids": [TV_GENRE_COMEDY, TV_GENRE_TALK],
        "character": "Self - Guest",
        "popularity": 950.0,
        "vote_count": 500,
        "first_air_date": "2014-02-17",
    }

    monkeypatch.setattr(
        "app.services.tmdb_service.get_tv_details",
        lambda tid, language="en-US", append_to_response="": target_details,
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.get_person_details",
        lambda pid, language="en-US": {"id": pid, "combined_credits": {"cast": [shared_talk_credit], "crew": []}},
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.discover_tv",
        lambda **kw: {"results": []},
    )

    feed = relationship_service.get_intelligent_similar_movies(50001, "tv", use_cache=False)
    titles = [item["title"] for item in feed["items"]]

    # Only the 1 genuinely relevant series is returned; talk shows are excluded and slots are NOT padded
    assert titles == ["Shadow Harbor"]
    assert classify_tv_format(shared_talk_credit) == "talk_news"
