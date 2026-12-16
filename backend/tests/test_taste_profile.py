"""Tests for Phase 3, Step 3.2: Persistent User Taste Profile architecture."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bson import ObjectId

from app.extensions import mongo
from app.models import (
    USER_TASTE_PROFILES_COLLECTION,
    create_review,
    get_taste_profile,
    record_activity_event,
    upsert_movie_feature,
    upsert_user_movie_state,
)
from app.services import taste_profile_service


def _seed_feature(
    tmdb_id: int,
    media_type: str = "movie",
    *,
    title: str,
    genres: list[dict],
    keywords: list[str],
    themes: list[str],
    patterns: list[str],
    tone: list[str],
    directors: list[dict],
    cast: list[dict],
    language: str = "en",
    year: int = 2010,
):
    tags = [f"genre:{g['name'].lower().replace(' ', '_')}" for g in genres]
    tags.extend(f"kw:{k.lower().replace(' ', '_')}" for k in keywords)
    tags.extend(f"theme:{t}" for t in themes)
    tags.extend(f"pattern:{p}" for p in patterns)
    tags.extend(f"tone:{tn}" for tn in tone)
    tags.extend(f"person:{d['id']}" for d in directors)
    tags.extend(f"person:{c['id']}" for c in cast[:5])
    tags.append(f"lang:{language}")
    tags.append(f"decade:{(year // 10) * 10}s")

    return upsert_movie_feature(
        tmdb_id,
        media_type,
        feature_data={
            "title": title,
            "release_year": year,
            "original_language": language,
            "genres": genres,
            "genre_ids": [g["id"] for g in genres],
            "keywords": [{"name": k} for k in keywords],
            "keyword_names": keywords,
            "themes": themes,
            "storytelling_patterns": patterns,
            "tone": tone,
            "directors": directors,
            "cast": cast,
            "normalized_tags": tags,
        },
    )


def test_new_user_with_no_activity_and_unviewed_watchlist_ignored(db_app):
    uid = str(ObjectId())
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)

    with db_app.app_context():
        # 1. Empty user
        empty_profile = taste_profile_service.recalculate_taste_profile(uid, now=now)
        assert empty_profile["user_id"] == uid
        assert empty_profile["insufficient_history"] is True
        assert empty_profile["confidence"] == 0.0
        assert empty_profile["preferred_genres"] == []
        assert empty_profile["supporting_activity"]["titles_engaged"] == 0

        # Persisted in MongoDB and unique per user_id
        fetched = get_taste_profile(uid)
        assert fetched is not None
        assert fetched["id"] == empty_profile["id"]
        assert mongo.get_db()[USER_TASTE_PROFILES_COLLECTION].count_documents({"user_id": ObjectId(uid)}) == 1

        # 2. Watchlist-only unviewed movie + detail_viewed must NOT infer preferences
        _seed_feature(
            550,
            title="Fight Club",
            genres=[{"id": 18, "name": "Drama"}],
            keywords=["twist ending"],
            themes=["psychological"],
            patterns=["plot_twist"],
            tone=["dark"],
            directors=[{"id": 7467, "name": "David Fincher"}],
            cast=[{"id": 819, "name": "Edward Norton"}],
            year=1999,
        )
        upsert_user_movie_state(
            uid,
            550,
            "movie",
            updates={"in_watchlist": True, "watched": False, "liked": False, "rating": None},
        )
        record_activity_event(user_id=uid, tmdb_id=550, media_type="movie", event_type="detail_viewed", occurred_at=now)
        record_activity_event(user_id=uid, tmdb_id=550, media_type="movie", event_type="watchlist_added", occurred_at=now)

        after_unviewed = taste_profile_service.recalculate_taste_profile(uid, now=now)
        assert after_unviewed["insufficient_history"] is True
        assert after_unviewed["preferred_genres"] == []
        assert after_unviewed["positive_preferences"] == {}


def test_weighted_positive_negative_rewatch_recency_and_missing_features(db_app):
    uid = str(ObjectId())
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)

    with db_app.app_context():
        # Sci-fi film 1: watched + liked + high rating + 3 watches (2 rewatches), recent
        _seed_feature(
            27205,
            title="Inception",
            genres=[{"id": 878, "name": "Science Fiction"}, {"id": 53, "name": "Thriller"}],
            keywords=["heist", "dream"],
            themes=["psychological", "heist"],
            patterns=["non_linear"],
            tone=["suspenseful"],
            directors=[{"id": 525, "name": "Christopher Nolan"}],
            cast=[{"id": 6193, "name": "Leonardo DiCaprio"}],
            language="en",
            year=2010,
        )
        upsert_user_movie_state(
            uid,
            27205,
            "movie",
            updates={
                "watched": True,
                "watch_count": 3,
                "liked": True,
                "rating": 9.5,
                "last_watched_at": now - timedelta(days=1),
                "rated_at": now - timedelta(days=1),
            },
        )

        # Drama film 2: single watch, recent, positive review
        _seed_feature(
            496243,
            title="Parasite",
            genres=[{"id": 18, "name": "Drama"}, {"id": 53, "name": "Thriller"}],
            keywords=["class divide"],
            themes=["family_dynamics"],
            patterns=["plot_twist"],
            tone=["dark", "satirical"],
            directors=[{"id": 21684, "name": "Bong Joon Ho"}],
            cast=[{"id": 20738, "name": "Song Kang-ho"}],
            language="ko",
            year=2019,
        )
        upsert_user_movie_state(
            uid,
            496243,
            "movie",
            updates={
                "watched": True,
                "watch_count": 1,
                "rating": 8.5,
                "last_watched_at": now - timedelta(days=2),
            },
        )
        create_review(
            user_id=uid,
            tmdb_id=496243,
            media_type="movie",
            body="Masterful social thriller.",
            verdict_id="masterpiece",
        )

        # Horror film 3: negative rating (1.5) -> produces negative preferences
        _seed_feature(
            666,
            title="Bad Slasher",
            genres=[{"id": 27, "name": "Horror"}],
            keywords=["slasher"],
            themes=["survival"],
            patterns=[],
            tone=["gritty"],
            directors=[{"id": 9991, "name": "Director Bad"}],
            cast=[{"id": 9992, "name": "Actor Bad"}],
            language="en",
            year=2022,
        )
        upsert_user_movie_state(
            uid,
            666,
            "movie",
            updates={
                "watched": True,
                "watch_count": 1,
                "rating": 1.5,
                "last_watched_at": now - timedelta(days=1),
                "rated_at": now - timedelta(days=1),
            },
        )

        # Watched movie 99999 with MISSING movie_features -> handled safely
        upsert_user_movie_state(
            uid,
            99999,
            "movie",
            updates={"watched": True, "watch_count": 1, "last_watched_at": now - timedelta(days=1)},
        )

        profile = taste_profile_service.recalculate_taste_profile(uid, now=now)
        assert profile["insufficient_history"] is False
        assert profile["confidence"] > 0.3
        assert profile["supporting_activity"]["watched_count"] == 4
        assert profile["supporting_activity"]["rewatched_count"] == 2
        assert profile["supporting_activity"]["missing_features_count"] == 1

        # Top genre is Thriller (present in both high-rated films)
        assert profile["preferred_genres"][0]["key"] == "thriller"
        assert any(d["name"] == "Christopher Nolan" for d in profile["favourite_directors"])
        assert any(a["name"] == "Leonardo DiCaprio" for a in profile["favourite_actors"])
        assert any(t["key"] == "psychological" for t in profile["favourite_themes"])
        assert any(p["key"] == "non_linear" for p in profile["storytelling_patterns"])
        assert any(tn["key"] == "suspenseful" for tn in profile["preferred_tones"])
        assert any(l["language"] == "ko" for l in profile["language_preferences"])
        assert any(dec["decade"] == "2010s" for dec in profile["decade_preferences"])

        # Negative preferences capture low-rated Horror signal
        assert profile["negative_preferences"].get("genre:horror", 0.0) > 0.0
        assert profile["net_tag_scores"]["genre:horror"] < 0.0
        assert profile["positive_preferences"]["genre:science_fiction"] > 0.0


def test_recency_decay_duplicate_events_and_incremental_parity(db_app):
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    uid_recent = str(ObjectId())
    uid_old = str(ObjectId())

    with db_app.app_context():
        _seed_feature(
            101,
            title="Action Hit",
            genres=[{"id": 28, "name": "Action"}],
            keywords=["chase"],
            themes=["revenge"],
            patterns=[],
            tone=["intense"],
            directors=[{"id": 11, "name": "Dir A"}],
            cast=[{"id": 22, "name": "Actor A"}],
            year=2020,
        )
        _seed_feature(
            102,
            title="Comedy Hit",
            genres=[{"id": 35, "name": "Comedy"}],
            keywords=["banter"],
            themes=["friendship"],
            patterns=[],
            tone=["humorous"],
            directors=[{"id": 12, "name": "Dir B"}],
            cast=[{"id": 23, "name": "Actor B"}],
            year=2021,
        )

        # 1. Recency: identical rating/watch, recent vs 180 days ago
        upsert_user_movie_state(
            uid_recent, 101, "movie", updates={"watched": True, "watch_count": 1, "rating": 8.0, "last_watched_at": now - timedelta(days=1)}
        )
        upsert_user_movie_state(
            uid_old, 101, "movie", updates={"watched": True, "watch_count": 1, "rating": 8.0, "last_watched_at": now - timedelta(days=180)}
        )
        p_recent = taste_profile_service.recalculate_taste_profile(uid_recent, now=now)
        p_old = taste_profile_service.recalculate_taste_profile(uid_old, now=now)
        assert p_recent["net_tag_scores"]["genre:action"] > p_old["net_tag_scores"]["genre:action"]

        # 2. Duplicate activity events do not inflate score
        record_activity_event(user_id=uid_recent, tmdb_id=101, media_type="movie", event_type="watched", occurred_at=now)
        record_activity_event(user_id=uid_recent, tmdb_id=101, media_type="movie", event_type="watched", occurred_at=now)
        p_dup = taste_profile_service.recalculate_taste_profile(uid_recent, now=now)
        assert p_dup["supporting_activity"]["events_processed"] == 1
        assert p_dup["net_tag_scores"]["genre:action"] == p_recent["net_tag_scores"]["genre:action"]

        # 3. Incremental update matches full recalculation and rejects duplicate event_id
        upsert_user_movie_state(
            uid_recent, 102, "movie", updates={"watched": True, "watch_count": 2, "liked": True, "last_watched_at": now}
        )
        p_inc_1 = taste_profile_service.apply_incremental_update(
            uid_recent, tmdb_id=102, media_type="movie", event_id="evt-102-a", now=now
        )
        # Replaying same event_id is an idempotent no-op
        p_inc_dup = taste_profile_service.apply_incremental_update(
            uid_recent, tmdb_id=102, media_type="movie", event_id="evt-102-a", now=now
        )
        assert p_inc_dup["net_tag_scores"] == p_inc_1["net_tag_scores"]

        p_full = taste_profile_service.recalculate_taste_profile(uid_recent, now=now)
        assert p_inc_1["net_tag_scores"] == p_full["net_tag_scores"]
        assert p_inc_1["preferred_genres"] == p_full["preferred_genres"]
        assert p_inc_1["supporting_activity"]["rewatched_count"] == p_full["supporting_activity"]["rewatched_count"]


def test_historical_baseline_ledger_reversals_interruption_and_rebuild_parity(db_app, monkeypatch):
    """Verify >800 items folding, baseline reversals, verdict/rewatch changes, replay, crash recovery, and parity."""
    from bson import ObjectId
    import pytest
    from app.models.taste_profile_model import (
        USER_TASTE_CONTRIBUTIONS_COLLECTION,
        get_taste_contribution,
    )
    from app.models.review_model import update_review
    from app.services import activity_service

    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    uid = str(ObjectId())
    total_titles = 812

    with db_app.app_context():
        # 1. Seed 812 distinct titles & features: oldest 12 will fold into historical_baseline
        docs = []
        state_docs = []
        event_docs = []
        for idx in range(total_titles):
            tid = 50000 + idx
            # Older items (< 12) use distinct tags so we can assert exact reversal cleanly
            if idx < 12:
                gname = "Action" if idx % 2 == 0 else "Drama"
                gtag = f"genre:{gname.lower()}"
                gid = 28 if idx % 2 == 0 else 18
                dir_id = 7000 + idx
                dir_name = f"Old Director {idx}"
            else:
                gname = "Comedy"
                gtag = "genre:comedy"
                gid = 35
                dir_id = 8000
                dir_name = "Recent Director"

            docs.append(
                {
                    "tmdb_id": tid,
                    "media_type": "movie",
                    "title": f"Movie {tid}",
                    "release_year": 2015,
                    "original_language": "en",
                    "genres": [{"id": gid, "name": gname}],
                    "keyword_names": [],
                    "themes": [],
                    "storytelling_patterns": [],
                    "tone": [],
                    "directors": [{"id": dir_id, "name": dir_name}],
                    "cast": [],
                    "normalized_tags": [gtag, f"person:{dir_id}", "lang:en", "decade:2010s"],
                    "created_at": now,
                    "updated_at": now,
                }
            )
            dt = now - timedelta(days=(total_titles - idx))
            state_docs.append(
                {
                    "user_id": ObjectId(uid),
                    "tmdb_id": tid,
                    "media_type": "movie",
                    "watched": True,
                    "watch_count": 2 if idx == 2 else 1,
                    "first_watched_at": dt,
                    "last_watched_at": dt,
                    "in_watchlist": False,
                    "liked": False,
                    "rating": 8.0 if idx == 0 else (None if idx in (1, 2) else 7.5),
                    "rated_at": dt if idx not in (1, 2) else None,
                    "created_at": dt,
                    "updated_at": dt,
                }
            )
            event_docs.append(
                {
                    "user_id": ObjectId(uid),
                    "tmdb_id": tid,
                    "media_type": "movie",
                    "event_type": "watched",
                    "value": None,
                    "occurred_at": dt,
                }
            )

        from app.extensions import mongo
        db = mongo.get_db()
        db["movie_features"].insert_many(docs)
        db["user_movie_states"].insert_many(state_docs)
        ev_res = db["activity_events"].insert_many(event_docs)
        oldest_event_id = str(ev_res.inserted_ids[0])

        # Seed a masterpiece review on folded item #1 (50001)
        old_review = create_review(
            user_id=uid,
            tmdb_id=50001,
            media_type="movie",
            title="Old Masterpiece",
            body="Loved it back then",
            verdict_id="masterpiece",
        )
        # Keep old review timestamp older so it stays in the folded baseline set initially
        db["reviews"].update_one(
            {"_id": ObjectId(old_review["id"])},
            {"$set": {"created_at": now - timedelta(days=900), "updated_at": now - timedelta(days=900)}},
        )

        # 2. Initial full calculation -> 800 in item_contributions, 12 in historical_baseline & ledger
        p0 = taste_profile_service.recalculate_taste_profile(uid, now=now)
        assert len(p0["item_contributions"]) == 800
        assert p0["historical_baseline"]["titles_engaged"] == 12
        assert db[USER_TASTE_CONTRIBUTIONS_COLLECTION].count_documents({"user_id": ObjectId(uid)}) == 12
        assert get_taste_contribution(uid, 50000, "movie") is not None
        assert get_taste_contribution(uid, 50001, "movie") is not None
        assert get_taste_contribution(uid, 50002, "movie") is not None
        assert "person:7000" in p0["net_tag_scores"]

        # 3. Remove rating & remove watched on folded item #0 (50000) -> completely leaves taste profile
        activity_service.remove_rating(uid, 50000, "movie")
        activity_service.remove_watched(uid, 50000, "movie")
        p_after_remove = taste_profile_service.get_taste_profile(uid)
        assert p_after_remove is not None
        assert "person:7000" not in p_after_remove["net_tag_scores"]
        assert get_taste_contribution(uid, 50000, "movie") is None

        # 4. Change verdict on folded item #1 (50001) from masterpiece -> skip without double-counting
        update_review(old_review["id"], verdict_id="skip")
        p_after_verdict = taste_profile_service.apply_incremental_update(
            uid, tmdb_id=50001, media_type="movie", now=now
        )
        assert p_after_verdict["net_tag_scores"]["person:7001"] < 0
        assert get_taste_contribution(uid, 50001, "movie") is None  # Promoted into active 800

        # 5. Remove rewatch contribution by calling remove_watched on folded item #2 (50002, watch_count=2)
        rewatch_before = p_after_verdict["supporting_activity"]["rewatched_count"]
        activity_service.remove_watched(uid, 50002, "movie")
        p_after_unwatch = taste_profile_service.apply_incremental_update(
            uid, tmdb_id=50002, media_type="movie", now=now
        )
        assert p_after_unwatch["supporting_activity"]["rewatched_count"] == rewatch_before - 1
        assert "person:7002" not in p_after_unwatch["net_tag_scores"]

        # 6. Replay oldest evicted activity event (behind watermark) -> idempotent no-op
        ev_count_before = p_after_unwatch["supporting_activity"]["events_processed"]
        p_replay = taste_profile_service.apply_incremental_update(
            uid, tmdb_id=50000, media_type="movie", event_id=oldest_event_id, now=now
        )
        assert p_replay["supporting_activity"]["events_processed"] == ev_count_before

        # 7. Recalculate multiple times -> deterministic identical results
        p_rebuild_1 = taste_profile_service.recalculate_taste_profile(uid, now=now)
        p_rebuild_2 = taste_profile_service.recalculate_taste_profile(uid, now=now)
        assert p_rebuild_1["net_tag_scores"] == p_rebuild_2["net_tag_scores"]
        assert p_rebuild_1["supporting_activity"] == p_rebuild_2["supporting_activity"]

        # 8. Compare incremental profile counts against authoritative rebuild
        assert p_after_unwatch["supporting_activity"]["titles_engaged"] == p_rebuild_1["supporting_activity"]["titles_engaged"]
        assert p_after_unwatch["supporting_activity"]["watched_count"] == p_rebuild_1["supporting_activity"]["watched_count"]
        assert p_after_unwatch["supporting_activity"]["rewatched_count"] == p_rebuild_1["supporting_activity"]["rewatched_count"]
        assert p_after_unwatch["supporting_activity"]["rated_count"] == p_rebuild_1["supporting_activity"]["rated_count"]
        assert p_after_unwatch["supporting_activity"]["reviews_count"] == p_rebuild_1["supporting_activity"]["reviews_count"]
        for key in ("person:7000", "person:7001", "person:7002"):
            assert round(p_after_unwatch["net_tag_scores"].get(key, 0.0), 3) == round(
                p_rebuild_1["net_tag_scores"].get(key, 0.0), 3
            )

        # 9. Simulate interrupted ledger write -> next get_or_build self-heals automatically
        def _crash_ledger(*args, **kwargs):
            raise RuntimeError("Simulated mid-update ledger write failure")

        monkeypatch.setattr(taste_profile_service, "apply_taste_contribution_ledger_delta", _crash_ledger)
        upsert_user_movie_state(
            uid,
            50003,
            "movie",
            updates={"watched": True, "watch_count": 2, "liked": True, "last_watched_at": now, "liked_at": now},
        )
        with pytest.raises(RuntimeError, match="Simulated mid-update ledger write failure"):
            taste_profile_service.apply_incremental_update(uid, tmdb_id=50003, media_type="movie", now=now)

        dirty_profile = taste_profile_service.get_taste_profile(uid)
        assert dirty_profile is not None and dirty_profile["ledger_pending"] is True

        monkeypatch.undo()
        healed = taste_profile_service.get_or_build_taste_profile(uid)
        assert healed["ledger_pending"] is False
        assert healed["supporting_activity"]["titles_engaged"] == p_rebuild_1["supporting_activity"]["titles_engaged"]
