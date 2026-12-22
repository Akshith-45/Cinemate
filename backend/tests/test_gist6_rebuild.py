"""Tests for the rebuilt CineMate Gist 6.0 engine (dossier, prompt, generation, fallback, routes)."""

from __future__ import annotations

import json
from unittest.mock import Mock

from bson import ObjectId

from app.models.movie_feature_model import upsert_movie_feature
from app.models.review_model import create_review
from app.models.user_movie_state_model import upsert_user_movie_state
from app.services import ai_gist_service, ai_provider_service, taste_profile_service
from app.services.gist_data_service import build_gist_dossier
from app.services.gist_prompt_service import (
    build_gist_system_prompt,
    build_gist_user_prompt,
    contains_prohibited_vocabulary,
    sanitize_prohibited_vocabulary,
)


def _seed_sample_catalogue() -> None:
    upsert_movie_feature(
        27205,
        "movie",
        feature_data={
            "title": "Inception",
            "genres": ["Action", "Science Fiction", "Thriller"],
            "directors": ["Christopher Nolan"],
            "actors": ["Leonardo DiCaprio", "Cillian Murphy"],
            "original_language": "en",
            "release_year": 2010,
            "popularity": 85.0,
        },
    )
    upsert_movie_feature(
        157336,
        "movie",
        feature_data={
            "title": "Interstellar",
            "genres": ["Adventure", "Drama", "Science Fiction"],
            "directors": ["Christopher Nolan"],
            "actors": ["Matthew McConaughey", "Anne Hathaway"],
            "original_language": "en",
            "release_year": 2014,
            "popularity": 92.0,
        },
    )
    upsert_movie_feature(
        550,
        "movie",
        feature_data={
            "title": "Fight Club",
            "genres": ["Drama", "Thriller"],
            "directors": ["David Fincher"],
            "actors": ["Brad Pitt", "Edward Norton"],
            "original_language": "en",
            "release_year": 1999,
            "popularity": 88.0,
        },
    )


def test_gist_dossier_separates_watchlist_and_captures_reviews_and_contradictions(db_app):
    with db_app.app_context():
        _seed_sample_catalogue()
        uid = ObjectId()
        # Watched + rewatched with low rating (contradiction)
        upsert_user_movie_state(
            uid,
            27205,
            "movie",
            updates={"watched": True, "watch_count": 4, "rating": 3.0, "liked": True},
        )
        # Watched with high rating + contradictory skip verdict review
        upsert_user_movie_state(
            uid,
            157336,
            "movie",
            updates={"watched": True, "watch_count": 1, "rating": 9.0},
        )
        create_review(
            user_id=uid,
            tmdb_id=157336,
            media_type="movie",
            title="Bro what was that ending 😭",
            body="The visuals ate but the screenplay needs therapy. Peak fiction.",
            verdict_id="skip",
        )
        # Unwatched watchlist item (must NEVER count as watched)
        upsert_user_movie_state(
            uid,
            550,
            "movie",
            updates={"watched": False, "watch_count": 0, "in_watchlist": True},
        )
        taste_profile_service.recalculate_taste_profile(uid)

        dossier = build_gist_dossier(uid)
        assert dossier["watched_count"] == 2
        assert dossier["watchlist_summary"]["unwatched_watchlist_count"] == 1
        assert "Fight Club" in dossier["watchlist_summary"]["sample_titles"]
        watched_titles = [item["title"] for item in dossier["viewing_history"]]
        assert "Fight Club" not in watched_titles
        assert "Inception" in watched_titles
        assert len(dossier["reviews_for_sentiment"]) == 1
        assert "visuals ate" in dossier["reviews_for_sentiment"][0]["body"]
        assert len(dossier["contradictions"]) >= 2


def test_gist_prompt_includes_genz_culture_sentiment_and_profanity_guard():
    sys_prompt = build_gist_system_prompt(humour_level=4, language="hinglish")
    for token in (
        "MANDATORY EXTREME GEN-Z SLANG DENSITY",
        "EVERY SINGLE SENTENCE",
        "blud",
        "lowkenuinely",
        "aura",
        "cooked",
        "delulu",
        "glazing",
        "crashout",
        "generational L",
        "Hinglish",
        "GEN-Z EMOJI VOCABULARY",
        "🥀",
        "😭🙏",
        "💀🥀",
        "🗿",
        "🫵",
    ):
        assert token in sys_prompt
    assert "NO mandatory structure" in sys_prompt

    user_prompt = build_gist_user_prompt({"watched_count": 3, "viewing_history": [{"title": "Inception"}]})
    assert "Inception" in user_prompt

    assert contains_prohibited_vocabulary("what the f*ck") is True
    assert contains_prohibited_vocabulary("blud is cooked") is False
    assert "[redacted]" in sanitize_prohibited_vocabulary("no wtf here")


def test_gist_gemini_primary_groq_fallback_and_honest_evidence_fallback(db_app, monkeypatch):
    dossier = {
        "insufficient_activity": False,
        "confidence": 0.85,
        "watched_count": 6,
        "total_rewatches": 2,
        "top_genres": [{"name": "Science Fiction", "count": 4}],
        "top_directors": [{"name": "Christopher Nolan", "count": 3}],
        "top_actors": [{"name": "Cillian Murphy", "count": 2}],
        "ratings_summary": {"average_rating": 8.4},
    }

    with db_app.app_context():
        ai_provider_service.reset_ai_metrics()
        db_app.config["GEMINI_API_KEY"] = "fake-gemini"
        db_app.config["GROQ_API_KEY"] = "fake-groq"
        db_app.config["PRIMARY_AI_PROVIDER"] = "gemini"
        db_app.config["FALLBACK_AI_PROVIDER"] = "groq"
        db_app.config["GIST_MAX_RETRIES"] = 0

        # 1. Gemini succeeds
        def fake_gemini_ok(url, **kwargs):
            resp = Mock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "headline": "Blud Pays Rent in Nolan's Timeline",
                                            "vibe_summary": "Six watches and half of them are Christopher Nolan.",
                                            "narrative": "Not blud treating Inception like a 9-to-5 shift.\n\nLowkenuinely impressive commitment to never touching grass.",
                                            "observations": ["Rewatched Nolan three times.", "8.4/10 avg rating with zero chill."],
                                            "tags": ["Nolan Lore", "Aura Farming"],
                                            "verdict_line": "Absolute cinema, zero sleep.",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
            return resp

        monkeypatch.setattr("app.services.ai_gist_service.requests.post", fake_gemini_ok)
        res = ai_gist_service.generate_gist_from_evidence(dossier, meme_context={"humour_level": 4, "language": "en"})
        assert res["provider_used"] == "gemini"
        assert res["provider_status"] == "success"
        assert res["generation_version"] == "6.0"
        assert res["headline"] == "Blud Pays Rent in Nolan's Timeline"
        assert "Not blud treating Inception" in res["narrative"]

        # 2. Gemini fails -> Groq fallback succeeds
        def fake_gemini_fail_groq_ok(url, **kwargs):
            resp = Mock()
            if "generativelanguage.googleapis.com" in url:
                resp.raise_for_status.side_effect = RuntimeError("503 Unavailable")
                return resp
            resp.raise_for_status.return_value = None
            resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "headline": "Sci-Fi Final Boss",
                                    "vibe_summary": "Locked into Christopher Nolan.",
                                    "narrative": "Bro is cooked on sci-fi timelines.",
                                }
                            )
                        }
                    }
                ]
            }
            return resp

        monkeypatch.setattr("app.services.ai_gist_service.requests.post", fake_gemini_fail_groq_ok)
        res2 = ai_gist_service.generate_gist_from_evidence(dossier)
        assert res2["provider_used"] == "groq"
        assert res2["provider_status"] == "success"

        # 3. Both fail -> honest evidence_fallback
        monkeypatch.setattr(
            "app.services.ai_gist_service.requests.post",
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Network down")),
        )
        res3 = ai_gist_service.generate_gist_from_evidence(dossier)
        assert res3["provider_used"] == "evidence_fallback"
        assert res3["provider_status"] == "fallback"
        assert "6 watched titles" in res3["vibe_summary"]


def test_gist_eligibility_threshold_progress_zero_one_two_and_three_signals(db_app, monkeypatch):
    with db_app.app_context():
        _seed_sample_catalogue()
        uid = ObjectId()

        # 0 signals
        g0 = ai_gist_service.get_or_generate_gist(uid)
        assert g0["insufficient_activity"] is True
        assert g0["gist"]["progress"] == {"current_signals": 0, "required_signals": 3}
        assert "3 cinematic signals" in g0["gist"]["verdict_line"]

        # 1 signal (1 watched title)
        upsert_user_movie_state(uid, 27205, "movie", updates={"watched": True, "watch_count": 1})
        taste_profile_service.recalculate_taste_profile(uid)
        g1 = ai_gist_service.get_or_generate_gist(uid)
        assert g1["insufficient_activity"] is True
        assert g1["gist"]["progress"] == {"current_signals": 1, "required_signals": 3}

        # 2 signals (2 watched titles)
        upsert_user_movie_state(uid, 157336, "movie", updates={"watched": True, "watch_count": 1})
        taste_profile_service.recalculate_taste_profile(uid)
        g2 = ai_gist_service.get_or_generate_gist(uid)
        assert g2["insufficient_activity"] is True
        assert g2["gist"]["progress"] == {"current_signals": 2, "required_signals": 3}

        # 3 signals (add rating -> unlocks Gist)
        upsert_user_movie_state(uid, 157336, "movie", updates={"watched": True, "watch_count": 1, "rating": 9.0})
        taste_profile_service.recalculate_taste_profile(uid)
        monkeypatch.setattr(
            "app.services.ai_gist_service.requests.post",
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("No external call")),
        )
        g3 = ai_gist_service.get_or_generate_gist(uid)
        assert g3["insufficient_activity"] is False
        assert g3["gist"]["status"] == "ready"
