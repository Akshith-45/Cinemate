"""Tests for AUD-001: TV episode, season, show completion, Season 0 Specials, and Continue Watching."""

from __future__ import annotations

from datetime import timedelta

from app.models.tv_progress_model import TV_EPISODE_PROGRESS_COLLECTION
from app.models.user_model import utc_now
from app.models.user_movie_state_model import get_user_movie_state, upsert_user_movie_state
from app.services import tmdb_service
from tests.test_stage1_communication import _login


def test_tv_episode_season_show_completion_specials_and_continue_watching(db_app, monkeypatch):
    client, user, headers = _login(
        db_app, monkeypatch, sub="tvp-1", email="tvp1@example.com", name="TV Tracker"
    )
    future_date = (utc_now().date() + timedelta(days=30)).isoformat()

    def fake_tv_details(tmdb_id, **_kwargs):
        return {
            "id": int(tmdb_id),
            "name": "Mystery Series",
            "status": "Returning Series",
            "first_air_date": "2023-01-01",
            "number_of_seasons": 2,
            "number_of_episodes": 4,
            "seasons": [
                {"season_number": 0, "episode_count": 1, "air_date": "2023-01-01"},
                {"season_number": 1, "episode_count": 2, "air_date": "2023-01-01"},
                {"season_number": 2, "episode_count": 2, "air_date": "2024-01-01"},
            ],
        }

    def fake_season_details(tmdb_id, season_number, **_kwargs):
        snum = int(season_number)
        if snum == 0:
            return {
                "season_number": 0,
                "episodes": [{"episode_number": 1, "name": "Pilot Special", "air_date": "2023-01-01"}],
            }
        if snum == 1:
            return {
                "season_number": 1,
                "episodes": [
                    {"episode_number": 1, "name": "Episode 1", "air_date": "2023-01-01"},
                    {"episode_number": 2, "name": "Episode 2", "air_date": "2023-01-08"},
                ],
            }
        return {
            "season_number": 2,
            "episodes": [
                {"episode_number": 1, "name": "S2 Episode 1", "air_date": "2024-01-01"},
                {"episode_number": 2, "name": "S2 Future", "air_date": future_date},
            ],
        }

    monkeypatch.setattr(tmdb_service, "get_tv_details", fake_tv_details)
    monkeypatch.setattr(tmdb_service, "get_tv_season_details", fake_season_details)

    # Unrelated movie with same numeric TMDB ID 1399 must remain independent
    with db_app.app_context():
        upsert_user_movie_state(
            user["id"],
            1399,
            media_type="movie",
            updates={"watched": True, "watch_count": 1},
        )

    # 1. Watch S1E1 -> show NOT completed, Continue Watching points to S1E2
    res1 = client.put("/api/activity/tv/1399/seasons/1/episodes/1/watched", headers=headers)
    assert res1.status_code == 200
    prog1 = res1.get_json()["data"]["progress"]
    assert prog1["episodes_watched_count"] == 1
    assert prog1["total_released_episodes"] == 3
    assert prog1["show_completed"] is False
    assert prog1["next_episode"]["season_number"] == 1
    assert prog1["next_episode"]["episode_number"] == 2

    with db_app.app_context():
        tv_state = get_user_movie_state(user["id"], 1399, "tv")
        assert tv_state is None or tv_state["watched"] is False
        mv_state = get_user_movie_state(user["id"], 1399, "movie")
        assert mv_state["watched"] is True

    cw1 = client.get("/api/activity/tv/continue-watching").get_json()["data"]["items"]
    assert len(cw1) == 1
    assert cw1[0]["next_episode"]["season_number"] == 1
    assert cw1[0]["next_episode"]["episode_number"] == 2

    # 2. Rewatching S1E1 increments watch_count without duplicate docs
    rewatch = client.put(
        "/api/activity/tv/1399/seasons/1/episodes/1/watched",
        json={"rewatch": True},
        headers=headers,
    )
    assert rewatch.status_code == 200
    assert rewatch.get_json()["data"]["episode"]["watch_count"] == 2
    assert rewatch.get_json()["data"]["progress"]["episodes_watched_count"] == 1

    with db_app.app_context():
        from app.extensions import mongo
        from bson import ObjectId

        doc_count = mongo.get_db()[TV_EPISODE_PROGRESS_COLLECTION].count_documents(
            {"user_id": ObjectId(user["id"]), "tmdb_id": 1399, "season_number": 1, "episode_number": 1}
        )
        assert doc_count == 1

    # 3. Season 0 Special tracked separately without completing Season 1 or Show
    sp = client.put("/api/activity/tv/1399/seasons/0/episodes/1/watched", headers=headers)
    assert sp.status_code == 200
    sp_prog = sp.get_json()["data"]["progress"]
    assert sp_prog["specials_watched_count"] == 1
    assert sp_prog["episodes_watched_count"] == 1
    assert sp_prog["show_completed"] is False

    # 4. Unreleased S2E2 cannot be marked watched
    unrel = client.put("/api/activity/tv/1399/seasons/2/episodes/2/watched", headers=headers)
    assert unrel.status_code == 400

    # 5. Complete S1E2 -> Season 1 completed, Show still incomplete
    res2 = client.put("/api/activity/tv/1399/seasons/1/episodes/2/watched", headers=headers)
    assert res2.status_code == 200
    prog2 = res2.get_json()["data"]["progress"]
    s1_meta = next(s for s in prog2["seasons"] if s["season_number"] == 1)
    assert s1_meta["completed"] is True
    assert prog2["show_completed"] is False

    # 6. Complete final released episode S2E1 -> Show completed & user_movie_states(tv) marked watched
    res3 = client.put("/api/activity/tv/1399/seasons/2/episodes/1/watched", headers=headers)
    assert res3.status_code == 200
    prog3 = res3.get_json()["data"]["progress"]
    assert prog3["show_completed"] is True
    assert prog3["next_episode"] is None

    with db_app.app_context():
        tv_state_done = get_user_movie_state(user["id"], 1399, "tv")
        assert tv_state_done is not None and tv_state_done["watched"] is True

    cw2 = client.get("/api/activity/tv/continue-watching").get_json()["data"]["items"]
    assert cw2 == []

    # 7. Unmark S2E1 -> watched becomes False cleanly
    unmark = client.delete("/api/activity/tv/1399/seasons/2/episodes/1/watched", headers=headers)
    assert unmark.status_code == 200
    assert unmark.get_json()["data"]["progress"]["show_completed"] is False
