"""Stage 4 backend tests: Polls, voting rules, and external GIF search."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.test_stage1_communication import _login


def test_stage4_polls_creation_voting_duplicate_prevention_and_closing_time(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s4-p1", email="p1@example.com", name="Poll Owner")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s4-p2", email="p2@example.com", name="Poll Member")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="s4-p3", email="p3@example.com", name="Poll Outsider")

    # Polls are disallowed in 1:1 direct DMs
    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    dm_id = dm.get_json()["data"]["conversation"]["id"]
    assert c2.post(f"/api/chat/conversations/{dm_id}/request/accept", headers=h2).status_code == 200
    assert (
        c1.post(
            f"/api/chat/conversations/{dm_id}/polls",
            json={"question": "Movie night?", "options": ["Dune", "Arrival"]},
            headers=h1,
        ).status_code
        == 400
    )

    # Create group conversation
    grp = c1.post(
        "/api/chat/conversations/group",
        json={"group_name": "Friday Watch", "participant_ids": [u2["id"]]},
        headers=h1,
    )
    grp_id = grp.get_json()["data"]["conversation"]["id"]

    # Create single-vote poll
    p1 = c1.post(
        f"/api/chat/conversations/{grp_id}/polls",
        json={
            "question": "Which sci-fi tonight?",
            "options": ["Interstellar", "Blade Runner 2049", "Arrival"],
            "allow_vote_change": False,
        },
        headers=h1,
    )
    assert p1.status_code == 201
    poll1 = p1.get_json()["data"]["poll"]
    poll1_id = poll1["id"]
    opt0_id = poll1["options"][0]["id"]
    opt1_id = poll1["options"][1]["id"]

    # Outsider cannot vote
    assert (
        c3.post(
            f"/api/chat/conversations/{grp_id}/polls/{poll1_id}/vote",
            json={"option_id": opt0_id},
            headers=h3,
        ).status_code
        == 403
    )

    # u2 votes once -> succeeds; duplicate/changed vote rejected (409)
    v1 = c2.post(
        f"/api/chat/conversations/{grp_id}/polls/{poll1_id}/vote",
        json={"option_id": opt0_id},
        headers=h2,
    )
    assert v1.status_code == 200
    assert v1.get_json()["data"]["poll"]["total_votes"] == 1
    assert (
        c2.post(
            f"/api/chat/conversations/{grp_id}/polls/{poll1_id}/vote",
            json={"option_id": opt1_id},
            headers=h2,
        ).status_code
        == 409
    )

    # Poll with allow_vote_change=True allows switching votes cleanly
    p2 = c1.post(
        f"/api/chat/conversations/{grp_id}/polls",
        json={
            "question": "Snack?",
            "options": ["Popcorn", "Nachos"],
            "allow_vote_change": True,
        },
        headers=h1,
    )
    assert p2.status_code == 201
    poll2 = p2.get_json()["data"]["poll"]
    assert c2.post(
        f"/api/chat/conversations/{grp_id}/polls/{poll2['id']}/vote",
        json={"option_id": poll2["options"][0]["id"]},
        headers=h2,
    ).status_code == 200
    v_switch = c2.post(
        f"/api/chat/conversations/{grp_id}/polls/{poll2['id']}/vote",
        json={"option_id": poll2["options"][1]["id"]},
        headers=h2,
    )
    assert v_switch.status_code == 200
    opts_after = v_switch.get_json()["data"]["poll"]["options"]
    assert opts_after[0]["vote_count"] == 0
    assert opts_after[1]["vote_count"] == 1

    # Past closes_at rejected on creation
    past_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    assert (
        c1.post(
            f"/api/chat/conversations/{grp_id}/polls",
            json={"question": "Expired?", "options": ["Yes", "No"], "closes_at": past_iso},
            headers=h1,
        ).status_code
        == 400
    )

    # Hydrated poll appears in message history and SSE emits poll.updated
    msgs = c2.get(f"/api/chat/conversations/{grp_id}/messages").get_json()["data"]["items"]
    assert any(m.get("poll") and m["poll"]["id"] == poll1_id and m["poll"]["my_vote_option_id"] == opt0_id for m in msgs)
    sse = c1.get(f"/api/chat/events?conversation_id={grp_id}&once=1").get_data(as_text=True)
    assert "event: poll.updated" in sse


def test_stage4_gif_proxy_retired_giphy_persistence_and_legacy_tenor_compat(db_app, monkeypatch):
    from datetime import datetime, timezone
    from bson import ObjectId
    from app.extensions import mongo
    from app.models import MESSAGES_COLLECTION

    c1, u1, h1 = _login(db_app, monkeypatch, sub="s4-g1", email="g1@example.com", name="Gif User")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s4-g2", email="g2@example.com", name="Gif Peer")

    # Backend GIF search proxy is retired
    assert c1.get("/api/chat/gifs/search?q=cinema").status_code == 404

    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    dm_id = dm.get_json()["data"]["conversation"]["id"]
    assert c2.post(f"/api/chat/conversations/{dm_id}/request/accept", headers=h2).status_code == 200

    # Send GIPHY attachment -> persists provider_id & metadata only (no CDN URL stored)
    sent = c1.post(
        f"/api/chat/conversations/{dm_id}/messages",
        json={
            "content": "Popcorn time",
            "attachments": [
                {
                    "type": "gif",
                    "provider": "giphy",
                    "provider_id": "gPopcorn123",
                    "title": "Popcorn",
                    "width": 200,
                    "height": 150,
                    "url": "https://media.giphy.com/media/gPopcorn123/200.gif",
                }
            ],
        },
        headers=h1,
    )
    assert sent.status_code == 201
    att = sent.get_json()["data"]["message"]["attachments"][0]
    assert att["provider"] == "giphy"
    assert att["provider_id"] == "gPopcorn123"
    assert "url" not in att
    assert "preview_url" not in att

    # Rejects new Tenor attachments, unsafe protocols, and untrusted hosts
    assert (
        c1.post(
            f"/api/chat/conversations/{dm_id}/messages",
            json={"attachments": [{"type": "gif", "provider": "tenor", "provider_id": "t1"}]},
            headers=h1,
        ).status_code
        == 400
    )
    assert (
        c1.post(
            f"/api/chat/conversations/{dm_id}/messages",
            json={
                "attachments": [
                    {"type": "gif", "provider": "giphy", "provider_id": "g1", "url": "javascript:alert(1)"}
                ]
            },
            headers=h1,
        ).status_code
        == 400
    )

    # Legacy Tenor message in DB remains readable for backward compatibility
    with db_app.app_context():
        db = mongo.get_db()
        db[MESSAGES_COLLECTION].insert_one(
            {
                "conversation_id": ObjectId(dm_id),
                "sender_id": ObjectId(u1["id"]),
                "content": "Legacy Tenor",
                "attachments": [
                    {
                        "type": "gif",
                        "provider": "tenor",
                        "provider_id": "legacy-t1",
                        "url": "https://media.tenor.com/legacy/t1.gif",
                    }
                ],
                "reactions": {},
                "created_at": datetime.now(timezone.utc),
            }
        )

    history = c2.get(f"/api/chat/conversations/{dm_id}/messages")
    assert history.status_code == 200
    items = history.get_json()["data"]["items"]
    assert any(
        m.get("attachments") and m["attachments"][0].get("provider") == "tenor"
        for m in items
    )


def test_media_attachment_normalizes_poster_url_and_hydrates_from_movie_cache(db_app):
    from app.extensions import mongo
    from app.services.attachment_service import validate_attachments

    with db_app.app_context():
        db = mongo.get_db()
        db["movie_cache"].insert_one(
            {
                "cache_key": "tmdb:movie:299534",
                "response_data": {
                    "id": 299534,
                    "title": "Avengers: Endgame",
                    "poster_path": "/or06FN3Dka5tukK1e9sl16pB3iy.jpg",
                    "release_date": "2019-04-24",
                    "genres": [{"id": 12, "name": "Adventure"}],
                },
            }
        )
        db["movie_cache"].insert_one(
            {
                "cache_key": "tmdb:tv:1399",
                "response_data": {
                    "id": 1399,
                    "name": "Game of Thrones",
                    "poster_path": "/1XS1oqL89opfnbLl8WnZY1O1uJx.jpg",
                    "first_air_date": "2011-04-17",
                    "genres": [{"id": 18, "name": "Drama"}],
                },
            }
        )

        # Missing poster_path hydrated from movie_cache
        hydrated_movie = validate_attachments(
            [{"type": "movie", "tmdb_id": 299534, "title": "Avengers: Endgame"}]
        )
        assert hydrated_movie[0]["poster_path"] == "/or06FN3Dka5tukK1e9sl16pB3iy.jpg"
        assert hydrated_movie[0]["release_year"] == "2019"
        assert hydrated_movie[0]["genres"] == ["Adventure"]

        hydrated_tv = validate_attachments(
            [{"type": "tv", "tmdb_id": 1399, "title": "Game of Thrones"}]
        )
        assert hydrated_tv[0]["poster_path"] == "/1XS1oqL89opfnbLl8WnZY1O1uJx.jpg"
        assert hydrated_tv[0]["release_year"] == "2011"
        assert hydrated_tv[0]["detail_path"] == "/tv/1399"

        # Full TMDB URL normalized cleanly to relative poster_path
        normalized = validate_attachments(
            [
                {
                    "type": "movie",
                    "tmdb_id": 550,
                    "title": "Fight Club",
                    "poster_path": "https://image.tmdb.org/t/p/w500/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg",
                }
            ]
        )
        assert normalized[0]["poster_path"] == "/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg"
