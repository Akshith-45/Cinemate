"""Tests verifying verdict-based taste learning, watched-alone neutrality, and explicit onboarding."""

from __future__ import annotations

from bson import ObjectId

from app.models import get_taste_profile, upsert_movie_feature
from app.services import (
    activity_service,
    preference_service,
    recommendation_service,
    review_service,
)


def _seed_movies() -> None:
    entries = [
        (
            27205,
            "Inception",
            [{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            ["psychological"],
            [{"id": 525, "name": "Christopher Nolan"}],
            120.0,
        ),
        (
            157336,
            "Interstellar",
            [{"id": 878, "name": "Science Fiction"}, {"id": 18, "name": "Drama"}],
            ["space_exploration"],
            [{"id": 525, "name": "Christopher Nolan"}],
            110.0,
        ),
        (
            493922,
            "Hereditary",
            [{"id": 27, "name": "Horror"}],
            ["family_dynamics"],
            [{"id": 1111, "name": "Ari Aster"}],
            90.0,
        ),
        (
            120,
            "Comedy Hit",
            [{"id": 35, "name": "Comedy"}],
            ["friendship"],
            [{"id": 2222, "name": "Comedy Dir"}],
            130.0,
        ),
    ]
    for tid, title, genres, themes, directors, pop in entries:
        tags = [f"genre:{g['name'].lower().replace(' ', '_')}" for g in genres]
        tags.extend(f"theme:{t}" for t in themes)
        tags.extend(f"person:{d['id']}" for d in directors)
        tags.extend(["lang:en", "decade:2010s"])
        upsert_movie_feature(
            tid,
            "movie",
            feature_data={
                "title": title,
                "release_year": 2014,
                "release_date": "2014-01-01",
                "original_language": "en",
                "popularity": pop,
                "vote_average": 8.0,
                "genres": genres,
                "themes": themes,
                "directors": directors,
                "normalized_tags": tags,
            },
        )


def test_watched_alone_does_not_inflate_likes_and_verdicts_drive_recommendations(db_app):
    with db_app.app_context():
        _seed_movies()
        user_id = ObjectId()

        # 1. Watching Horror (493922) alone must NOT inflate positive Horror preference
        activity_service.mark_watched(user_id, 493922, "movie")
        tp_after_watch = get_taste_profile(user_id)
        assert tp_after_watch is not None
        assert tp_after_watch["net_tag_scores"].get("genre:horror", 0.0) == 0.0

        # 2. Positive verdict ('masterpiece') on Inception (27205) boosts Sci-Fi/Thriller/Nolan
        review = review_service.create_review(
            user_id,
            27205,
            "movie",
            {
                "title": "Incredible",
                "body": "Mind-bending masterpiece.",
                "verdict_id": "masterpiece",
            },
        )
        tp_after_pos = get_taste_profile(user_id)
        assert tp_after_pos["net_tag_scores"]["genre:science_fiction"] > 1.0
        assert tp_after_pos["net_tag_scores"]["person:525"] > 1.0

        recs_pos = recommendation_service.get_recommendations(user_id, media_type="movie", allow_tmdb_fallback=False)
        # Interstellar (157336) shares Sci-Fi & Nolan, so it ranks above Comedy Hit (120) despite lower raw popularity
        ids_pos = [i["tmdb_id"] for i in recs_pos["items"]]
        assert ids_pos.index(157336) < ids_pos.index(120)

        # 3. Changing verdict to negative ('skip') reduces taste signal & demotes Interstellar
        review_service.update_review(
            user_id,
            review["id"],
            {"verdict_id": "skip"},
        )
        tp_after_skip = get_taste_profile(user_id)
        assert tp_after_skip["net_tag_scores"]["genre:science_fiction"] < 0.0
        assert tp_after_skip["net_tag_scores"]["person:525"] < 0.0

        recs_skip = recommendation_service.get_recommendations(user_id, media_type="movie", allow_tmdb_fallback=False)
        ids_skip = [i["tmdb_id"] for i in recs_skip["items"]]
        assert ids_skip.index(120) < ids_skip.index(157336)


def test_onboarding_preferences_before_and_after_and_blending_with_verdicts(db_app):
    with db_app.app_context():
        _seed_movies()
        user_id = ObjectId()

        # Before onboarding (or skipped): fallback_used is True (no Sci-Fi boost yet)
        before = recommendation_service.get_recommendations(user_id, media_type="movie", allow_tmdb_fallback=False)
        assert before["fallback_used"] is True
        before_ids = [i["tmdb_id"] for i in before["items"]]
        assert before_ids.index(120) < before_ids.index(157336)

        # Complete explicit preference onboarding (favourite Sci-Fi, disliked Comedy)
        preference_service.create_or_replace_preferences(
            user_id,
            {
                "genres": {"positive": ["Science Fiction"], "negative": ["Comedy"]},
                "languages": {"positive": ["en"]},
            },
        )
        after_onboarding = recommendation_service.get_recommendations(user_id, media_type="movie", allow_tmdb_fallback=False)
        assert after_onboarding["fallback_used"] is False
        after_ids = [i["tmdb_id"] for i in after_onboarding["items"]]
        assert after_ids[0] in {27205, 157336}
        assert after_ids[-1] == 120  # Comedy demoted by negative explicit preference

        # Add neutral verdict ('one_time_watch') on Hereditary -> limited influence, explicit Sci-Fi still leads
        review_service.create_review(
            user_id,
            493922,
            "movie",
            {"title": "Okay once", "body": "Decent tension.", "verdict_id": "one_time_watch"},
        )
        # Explicit preferences remain strictly separate from behavioural taste profile
        explicit = preference_service.get_preferences(user_id)
        tp = get_taste_profile(user_id)
        assert explicit["genres"]["positive"][0]["key"] == "science_fiction"
        assert "genre:science_fiction" not in tp["net_tag_scores"]
