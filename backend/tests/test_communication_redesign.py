"""Regression tests for CineMate complete communication system redesign."""

from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.extensions import mongo
from app.models import CONVERSATION_MEMBERS_COLLECTION, CONVERSATIONS_COLLECTION
from tests.test_stage1_communication import _login


def test_first_contact_message_request_accept_decline_and_legacy_compat(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="mr-u1", email="mr1@example.com", name="Requester One")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="mr-u2", email="mr2@example.com", name="Recipient Two")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="mr-u3", email="mr3@example.com", name="Decliner Three")

    # First contact creates a pending message request
    dm1 = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    assert dm1.status_code == 201
    conv1 = dm1.get_json()["data"]["conversation"]
    assert conv1["request_status"] == "pending"
    conv1_id = conv1["id"]

    # Duplicate request returns same pending conversation without duplicating
    dm1_dup = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    assert dm1_dup.status_code == 200
    assert dm1_dup.get_json()["data"]["conversation"]["id"] == conv1_id
    assert dm1_dup.get_json()["data"]["created"] is False

    # Self-messaging is prevented (400)
    assert (
        c1.post("/api/chat/conversations/direct", json={"target_user_id": u1["id"]}, headers=h1).status_code
        == 400
    )

    # Requester CAN send the first message while pending (201), but CANNOT send a 2nd message (403)
    first_send = c1.post(
        f"/api/chat/conversations/{conv1_id}/messages",
        json={"content": "Hello before accept"},
        headers=h1,
    )
    assert first_send.status_code == 201

    second_send = c1.post(
        f"/api/chat/conversations/{conv1_id}/messages",
        json={"content": "Second message before accept"},
        headers=h1,
    )
    assert second_send.status_code == 403

    # Recipient cannot reply while pending without accepting (403), but can preview first message (200)
    assert (
        c2.post(
            f"/api/chat/conversations/{conv1_id}/messages",
            json={"content": "Reply before accept"},
            headers=h2,
        ).status_code
        == 403
    )
    preview = c2.get(f"/api/chat/conversations/{conv1_id}/messages")
    assert preview.status_code == 200
    assert len(preview.get_json()["data"]["items"]) == 1

    # Requester and unrelated third party (u3) cannot accept or decline
    assert c1.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h1).status_code == 403
    assert c3.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h3).status_code == 403
    assert c3.post(f"/api/chat/conversations/{conv1_id}/request/decline", headers=h3).status_code == 403

    # Incoming / outgoing requests list
    reqs_u2 = c2.get("/api/chat/requests").get_json()["data"]
    assert any(r["id"] == conv1_id for r in reqs_u2["incoming"])
    reqs_u1 = c1.get("/api/chat/requests").get_json()["data"]
    assert any(r["id"] == conv1_id for r in reqs_u1["outgoing"])

    # Recipient accepts -> messaging & attachments unlocked
    acc = c2.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h2)
    assert acc.status_code == 200
    assert acc.get_json()["data"]["conversation"]["request_status"] == "accepted"

    ok_msg = c1.post(
        f"/api/chat/conversations/{conv1_id}/messages",
        json={"content": "Now we can chat!"},
        headers=h1,
    )
    assert ok_msg.status_code == 201

    # Decline flow blocks requester permanently from spamming
    dm2 = c1.post("/api/chat/conversations/direct", json={"target_user_id": u3["id"]}, headers=h1)
    conv2_id = dm2.get_json()["data"]["conversation"]["id"]
    dec = c3.post(f"/api/chat/conversations/{conv2_id}/request/decline", headers=h3)
    assert dec.status_code == 200
    assert dec.get_json()["data"]["conversation"]["request_status"] == "declined"

    # API bypass blocked after decline (both send and re-initiating DM)
    assert (
        c1.post(
            f"/api/chat/conversations/{conv2_id}/messages",
            json={"content": "Bypass attempt"},
            headers=h1,
        ).status_code
        == 403
    )
    re_init = c1.post("/api/chat/conversations/direct", json={"target_user_id": u3["id"]}, headers=h1)
    assert re_init.status_code == 200
    assert re_init.get_json()["data"]["conversation"]["request_status"] == "declined"

    # Legacy DM without request_status remains authorized
    with db_app.app_context():
        db = mongo.get_db()
        legacy_id = ObjectId()
        u2_oid = ObjectId(u2["id"])
        u3_oid = ObjectId(u3["id"])
        now = datetime.now(timezone.utc)
        db[CONVERSATIONS_COLLECTION].insert_one(
            {
                "_id": legacy_id,
                "conversation_type": "direct",
                "direct_key": f"legacy:{u2_oid}:{u3_oid}",
                "participant_ids": [u2_oid, u3_oid],
                "creator_id": u2_oid,
                "last_message": None,
                "last_message_at": now,
                "created_at": now,
                "updated_at": now,
            }
        )
        db[CONVERSATION_MEMBERS_COLLECTION].insert_many(
            [
                {"conversation_id": legacy_id, "user_id": u2_oid, "role": "member", "joined_at": now},
                {"conversation_id": legacy_id, "user_id": u3_oid, "role": "member", "joined_at": now},
            ]
        )

    legacy_send = c2.post(
        f"/api/chat/conversations/{legacy_id}/messages",
        json={"content": "Legacy DM works"},
        headers=h2,
    )
    assert legacy_send.status_code == 201


def test_sender_identity_text_with_attachments_and_semantic_previews(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="id-u1", email="id1@example.com", name="Alex Mercer")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="id-u2", email="id2@example.com", name="Sam Carter")

    grp = c1.post(
        "/api/chat/conversations/group",
        json={"group_name": "Preview & Identity Group", "participant_ids": [u2["id"]]},
        headers=h1,
    )
    assert grp.status_code == 201
    conv_id = grp.get_json()["data"]["conversation"]["id"]

    # 1. Movie-only attachment -> preview "Shared a movie" & real sender identity
    m_movie = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "",
            "attachments": [{"type": "movie", "tmdb_id": 299534, "title": "Avengers: Endgame"}],
        },
        headers=h1,
    )
    assert m_movie.status_code == 201
    msg1 = m_movie.get_json()["data"]["message"]
    assert msg1["sender"]["display_name"] == "Alex Mercer"
    assert msg1["sender"]["display_name"] != "CineMate User"

    convs = c1.get("/api/chat/conversations").get_json()["data"]["items"]
    target_conv = next(c for c in convs if c["id"] == conv_id)
    assert target_conv["last_message"]["preview"] == "Shared a movie"

    # 2. GIF-only attachment -> preview "Sent a GIF" (not "[GIF] Dog Side Eyes GIF")
    m_gif = c2.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "",
            "attachments": [
                {"type": "gif", "provider": "giphy", "provider_id": "xyz99", "title": "Dog Side Eyes GIF"}
            ],
        },
        headers=h2,
    )
    assert m_gif.status_code == 201
    assert m_gif.get_json()["data"]["message"]["sender"]["display_name"] == "Sam Carter"
    convs = c1.get("/api/chat/conversations").get_json()["data"]["items"]
    assert next(c for c in convs if c["id"] == conv_id)["last_message"]["preview"] == "Sent a GIF"

    # 3. Text + TV attachment -> preserves BOTH text and attachment; preview is text
    m_both = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "Binge this tonight!",
            "attachments": [{"type": "tv", "tmdb_id": 1399, "title": "Game of Thrones"}],
        },
        headers=h1,
    )
    assert m_both.status_code == 201
    both_msg = m_both.get_json()["data"]["message"]
    assert both_msg["content"] == "Binge this tonight!"
    assert len(both_msg["attachments"]) == 1
    assert both_msg["attachments"][0]["type"] == "tv"

    # Verify history pagination preserves sender identity and text+attachment
    history = c2.get(f"/api/chat/conversations/{conv_id}/messages").get_json()["data"]["items"]
    assert all(item["sender"]["display_name"] in {"Alex Mercer", "Sam Carter"} for item in history)
    last_item = history[-1]
    assert last_item["content"] == "Binge this tonight!"
    assert last_item["attachments"][0]["title"] == "Game of Thrones"


def test_group_management_and_cinebot_permissions(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="cb-u1", email="cb1@example.com", name="Group Owner")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="cb-u2", email="cb2@example.com", name="Group Member")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="cb-u3", email="cb3@example.com", name="Outsider")

    grp = c1.post(
        "/api/chat/conversations/group",
        json={"group_name": "Sci-Fi Club", "participant_ids": [u2["id"]]},
        headers=h1,
    )
    assert grp.status_code == 201
    conv_id = grp.get_json()["data"]["conversation"]["id"]

    # Non-admin cannot rename group
    assert (
        c2.patch(
            f"/api/chat/conversations/{conv_id}",
            json={"group_name": "Hacked"},
            headers=h2,
        ).status_code
        == 403
    )

    # Owner renames group & keeps CineBot enabled
    upd = c1.patch(
        f"/api/chat/conversations/{conv_id}",
        json={"group_name": "Nolan & Sci-Fi Club", "cinebot_enabled": True},
        headers=h1,
    )
    assert upd.status_code == 200
    assert upd.get_json()["data"]["conversation"]["group_name"] == "Nolan & Sci-Fi Club"

    # CineBot /quiz + quiz answer scoring
    quiz_res = c2.post(
        f"/api/chat/conversations/{conv_id}/cinebot",
        json={"command": "quiz"},
        headers=h2,
    )
    assert quiz_res.status_code == 201
    quiz_msg = quiz_res.get_json()["data"]["message"]
    assert quiz_msg["is_bot"] is True
    assert quiz_msg["bot_metadata"]["kind"] == "quiz"

    ans_res = c2.post(
        f"/api/chat/conversations/{conv_id}/cinebot",
        json={"command": "quiz_answer", "option_index": 1},
        headers=h2,
    )
    assert ans_res.status_code == 200
    assert "scores" in ans_res.get_json()["data"]

    # Member sends a message, then /summary only sees messages from this group and outsider cannot access
    c2.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Interstellar docking scene is peak cinema."},
        headers=h2,
    )
    assert (
        c3.post(f"/api/chat/conversations/{conv_id}/cinebot", json={"command": "summary"}, headers=h3).status_code
        == 403
    )
    sum_res = c1.post(f"/api/chat/conversations/{conv_id}/cinebot", json={"command": "summary"}, headers=h1)
    assert sum_res.status_code == 201
    summary_text = sum_res.get_json()["data"]["message"]["content"]
    assert "Conversation Summary" in summary_text
    assert "Interstellar docking scene" in summary_text

    # Owner disables CineBot -> bot invocations blocked (403)
    disable_res = c1.patch(
        f"/api/chat/conversations/{conv_id}",
        json={"cinebot_enabled": False},
        headers=h1,
    )
    assert disable_res.status_code == 200
    assert (
        c2.post(
            f"/api/chat/conversations/{conv_id}/cinebot",
            json={"command": "recommend", "arg": "sci-fi"},
            headers=h2,
        ).status_code
        == 403
    )

    # CineBot cannot be invoked in 1:1 DMs
    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    dm_id = dm.get_json()["data"]["conversation"]["id"]
    assert (
        c1.post(f"/api/chat/conversations/{dm_id}/cinebot", json={"command": "quiz"}, headers=h1).status_code == 403
    )


def test_pending_dm_deleting_initial_message_and_invalid_payload_slot_handling(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="del-u1", email="del1@example.com", name="Requester Del")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="del-u2", email="del2@example.com", name="Recipient Del")

    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    assert dm.status_code == 201
    conv_id = dm.get_json()["data"]["conversation"]["id"]

    # Empty/invalid first payload returns 400 and does NOT consume the first-message slot
    invalid_send = c1.post(f"/api/chat/conversations/{conv_id}/messages", json={"content": "   "}, headers=h1)
    assert invalid_send.status_code == 400

    first_send = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Initial message"},
        headers=h1,
    )
    assert first_send.status_code == 201
    first_msg_id = first_send.get_json()["data"]["message"]["id"]

    # Soft-deleting the initial message while pending must NOT allow another first-contact message
    del_res = c1.delete(f"/api/chat/conversations/{conv_id}/messages/{first_msg_id}", headers=h1)
    assert del_res.status_code == 200

    retry_send = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Bypass after delete"},
        headers=h1,
    )
    assert retry_send.status_code == 403

    # Recipient accepting unlocks normal messaging
    acc = c2.post(f"/api/chat/conversations/{conv_id}/request/accept", headers=h2)
    assert acc.status_code == 200
    assert (
        c1.post(
            f"/api/chat/conversations/{conv_id}/messages",
            json={"content": "Unlocked after accept"},
            headers=h1,
        ).status_code
        == 201
    )


def test_pending_dm_concurrent_first_message_attempts_allow_only_one(db_app, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from app.models import MESSAGES_COLLECTION
    from app.services import chat_service
    from app.utils.errors import AuthorizationError

    c1, u1, h1 = _login(db_app, monkeypatch, sub="conc-u1", email="conc1@example.com", name="Concurrent Req")
    _c2, u2, _h2 = _login(db_app, monkeypatch, sub="conc-u2", email="conc2@example.com", name="Concurrent Rec")

    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    assert dm.status_code == 201
    conv_id = dm.get_json()["data"]["conversation"]["id"]

    barrier = threading.Barrier(4)

    def _attempt(idx: int) -> str:
        with db_app.app_context():
            barrier.wait(timeout=5)
            try:
                chat_service.send_message(conv_id, u1["id"], content=f"Race attempt {idx}")
                return "ok"
            except AuthorizationError:
                return "blocked"

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_attempt, range(4)))

    assert results.count("ok") == 1
    assert results.count("blocked") == 3
    with db_app.app_context():
        count = mongo.get_db()[MESSAGES_COLLECTION].count_documents({"conversation_id": ObjectId(conv_id)})
        assert count == 1
