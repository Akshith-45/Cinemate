"""Stage 1 backend tests: Unified messaging, conversations, attachments, and SSE realtime."""

from __future__ import annotations


def _login(app, monkeypatch, *, sub: str, email: str, name: str):
    client = app.test_client()
    nonce_holder = {"nonce": ""}

    def fake_verify(token, req, audience):
        return {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/a.png",
            "nonce": nonce_holder["nonce"],
        }

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify,
    )
    init_res = client.get("/api/auth/google/init")
    init_data = init_res.get_json()["data"]
    nonce_holder["nonce"] = init_data["nonce"]
    res = client.post(
        "/api/auth/google",
        json={"id_token": f"tok-{sub}", "state": init_data["state"]},
    )
    assert res.status_code in {200, 201}
    data = res.get_json()["data"]
    return client, data["user"], {"X-CSRF-Token": data["csrf_token"]}


def test_stage1_auth_dm_uniqueness_and_unauthorized_access(db_app, monkeypatch):
    anon = db_app.test_client()
    assert anon.get("/api/chat/conversations").status_code == 401
    assert anon.get("/api/chat/events?once=1").status_code == 401

    c1, u1, h1 = _login(db_app, monkeypatch, sub="s1-u1", email="u1@example.com", name="User One")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s1-u2", email="u2@example.com", name="User Two")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="s1-u3", email="u3@example.com", name="User Three")

    # Self-DM rejected
    self_res = c1.post("/api/chat/conversations/direct", json={"target_user_id": u1["id"]}, headers=h1)
    assert self_res.status_code == 400

    # Create DM u1 -> u2
    r1 = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    assert r1.status_code == 201
    conv_id = r1.get_json()["data"]["conversation"]["id"]
    assert r1.get_json()["data"]["created"] is True

    # Reverse DM u2 -> u1 returns same conversation (duplicate DM prevented)
    r2 = c2.post("/api/chat/conversations/direct", json={"target_user_id": u1["id"]}, headers=h2)
    assert r2.status_code == 200
    assert r2.get_json()["data"]["conversation"]["id"] == conv_id
    assert r2.get_json()["data"]["created"] is False

    # Non-member u3 cannot read, send, or subscribe to u1-u2 DM
    assert c3.get(f"/api/chat/conversations/{conv_id}").status_code == 403
    assert c3.get(f"/api/chat/conversations/{conv_id}/messages").status_code == 403
    assert c3.post(f"/api/chat/conversations/{conv_id}/messages", json={"content": "hi"}, headers=h3).status_code == 403
    assert c3.get(f"/api/chat/events?conversation_id={conv_id}&once=1").status_code == 403


def test_stage1_messages_pagination_edit_delete_and_attachments(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s1-m1", email="m1@example.com", name="Msg One")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s1-m2", email="m2@example.com", name="Msg Two")

    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    conv_id = dm.get_json()["data"]["conversation"]["id"]
    # Recipient accepts the first-contact message request before exchanging messages
    accept_res = c2.post(f"/api/chat/conversations/{conv_id}/request/accept", headers=h2)
    assert accept_res.status_code == 200

    # Send 3 messages (including movie, tv, gif, link attachments)
    m1 = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "YOU HAVE TO WATCH THIS BRO",
            "attachments": [
                {
                    "type": "movie",
                    "tmdb_id": 157336,
                    "title": "Interstellar",
                    "poster_path": "/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
                    "release_date": "2014-11-05",
                    "genres": ["Science Fiction"],
                },
                {
                    "type": "gif",
                    "provider": "giphy",
                    "provider_id": "abc123",
                    "url": "https://media.giphy.com/media/abc123/200.gif",
                },
            ],
        },
        headers=h1,
    )
    assert m1.status_code == 201
    msg1_id = m1.get_json()["data"]["message"]["id"]
    assert len(m1.get_json()["data"]["message"]["attachments"]) == 2

    m2 = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "Also check this show and link",
            "reply_to_id": msg1_id,
            "attachments": [
                {"type": "tv", "tmdb_id": 1396, "title": "Breaking Bad", "release_year": "2008"},
                {"type": "link", "url": "https://www.imdb.com/title/tt0816692/", "title": "IMDb"},
            ],
        },
        headers=h1,
    )
    assert m2.status_code == 201
    msg2_id = m2.get_json()["data"]["message"]["id"]

    m3 = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Third message"},
        headers=h1,
    )
    assert m3.status_code == 201

    # Invalid attachments rejected (untrusted host and retired Tenor provider)
    bad_gif = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"attachments": [{"type": "gif", "provider": "giphy", "provider_id": "1", "url": "https://evil.example/x.gif"}]},
        headers=h1,
    )
    assert bad_gif.status_code == 400
    tenor_gif = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"attachments": [{"type": "gif", "provider": "tenor", "provider_id": "1", "url": "https://media.tenor.com/x.gif"}]},
        headers=h1,
    )
    assert tenor_gif.status_code == 400

    bad_link = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"attachments": [{"type": "link", "url": "http://127.0.0.1:5000/secret"}]},
        headers=h1,
    )
    assert bad_link.status_code == 400

    bad_type = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"attachments": [{"type": "video", "url": "https://example.com/v.mp4"}]},
        headers=h1,
    )
    assert bad_type.status_code == 400

    # Unread count for u2 is 3 before read
    list_u2 = c2.get("/api/chat/conversations").get_json()["data"]["items"]
    assert list_u2[0]["unread_count"] == 3

    # Paginated history (limit=2 -> m2, m3; then before_id -> m1)
    p1 = c2.get(f"/api/chat/conversations/{conv_id}/messages?limit=2").get_json()["data"]
    assert [x["content"] for x in p1["items"]] == ["Also check this show and link", "Third message"]
    assert p1["has_more"] is True
    p2 = c2.get(f"/api/chat/conversations/{conv_id}/messages?limit=2&before_id={p1['next_cursor']}").get_json()["data"]
    assert [x["id"] for x in p2["items"]] == [msg1_id]
    assert p2["has_more"] is False

    # Mark read clears unread count
    assert c2.post(f"/api/chat/conversations/{conv_id}/read", json={"message_id": msg2_id}, headers=h2).status_code == 200
    list_u2_after = c2.get("/api/chat/conversations").get_json()["data"]["items"]
    assert list_u2_after[0]["unread_count"] == 1  # m3 is after m2

    # Edit: u2 cannot edit u1's message; u1 can
    assert c2.patch(f"/api/chat/conversations/{conv_id}/messages/{msg1_id}", json={"content": "hacked"}, headers=h2).status_code == 403
    edit_res = c1.patch(f"/api/chat/conversations/{conv_id}/messages/{msg1_id}", json={"content": "Updated text"}, headers=h1)
    assert edit_res.status_code == 200
    assert edit_res.get_json()["data"]["message"]["is_edited"] is True

    # Soft delete
    del_res = c1.delete(f"/api/chat/conversations/{conv_id}/messages/{msg1_id}", headers=h1)
    assert del_res.status_code == 200
    assert del_res.get_json()["data"]["message"]["is_deleted"] is True
    assert del_res.get_json()["data"]["message"]["content"] == ""

    # Typing + SSE stream delivery
    assert c1.post(f"/api/chat/conversations/{conv_id}/typing", json={"is_typing": True}, headers=h1).status_code == 200
    sse_res = c2.get(f"/api/chat/events?conversation_id={conv_id}&once=1")
    assert sse_res.status_code == 200
    sse_body = sse_res.get_data(as_text=True)
    assert "event: connected" in sse_body
    assert "event: message.created" in sse_body
    assert "event: typing.start" in sse_body


def test_stage1_group_conversations_and_permissions(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s1-g1", email="g1@example.com", name="Group Owner")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s1-g2", email="g2@example.com", name="Group Member")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="s1-g3", email="g3@example.com", name="Group Guest")

    grp = c1.post(
        "/api/chat/conversations/group",
        json={"group_name": "Sci-Fi Club", "participant_ids": [u2["id"]]},
        headers=h1,
    )
    assert grp.status_code == 201
    conv_id = grp.get_json()["data"]["conversation"]["id"]

    # Non-owner u2 cannot add u3
    assert c2.post(f"/api/chat/conversations/{conv_id}/members", json={"participant_ids": [u3["id"]]}, headers=h2).status_code == 403

    # Owner u1 adds u3
    add_res = c1.post(f"/api/chat/conversations/{conv_id}/members", json={"participant_ids": [u3["id"]]}, headers=h1)
    assert add_res.status_code == 200
    assert len(add_res.get_json()["data"]["conversation"]["participant_ids"]) == 3

    # u3 can self-leave
    leave_res = c3.delete(f"/api/chat/conversations/{conv_id}/members/{u3['id']}", headers=h3)
    assert leave_res.status_code == 200
    assert u3["id"] not in leave_res.get_json()["data"]["participant_ids"]


def test_stage2_message_reactions_and_notifications(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s2-r1", email="r1@example.com", name="React One")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s2-r2", email="r2@example.com", name="React Two")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="s2-r3", email="r3@example.com", name="React Three")

    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
    conv_id = dm.get_json()["data"]["conversation"]["id"]
    # Recipient accepts the first-contact message request before exchanging messages
    accept_res = c2.post(f"/api/chat/conversations/{conv_id}/request/accept", headers=h2)
    assert accept_res.status_code == 200

    sent = c1.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Peak cinema"},
        headers=h1,
    )
    assert sent.status_code == 201
    msg_id = sent.get_json()["data"]["message"]["id"]

    # Non-member cannot react
    assert (
        c3.post(
            f"/api/chat/conversations/{conv_id}/messages/{msg_id}/reactions",
            json={"emoji": "🔥"},
            headers=h3,
        ).status_code
        == 403
    )

    # Toggle add reaction
    add_r = c2.post(
        f"/api/chat/conversations/{conv_id}/messages/{msg_id}/reactions",
        json={"emoji": "🔥"},
        headers=h2,
    )
    assert add_r.status_code == 200
    assert add_r.get_json()["data"]["added"] is True
    assert u2["id"] in add_r.get_json()["data"]["message"]["reactions"]["🔥"]

    # Toggle remove reaction
    rem_r = c2.post(
        f"/api/chat/conversations/{conv_id}/messages/{msg_id}/reactions",
        json={"emoji": "🔥"},
        headers=h2,
    )
    assert rem_r.status_code == 200
    assert rem_r.get_json()["data"]["added"] is False
    assert "🔥" not in rem_r.get_json()["data"]["message"]["reactions"]

    # Notification delivered to u2 via existing notifications endpoint
    notif_res = c2.get("/api/notifications")
    assert notif_res.status_code == 200
    items = notif_res.get_json()["data"]["items"]
    assert any(n["notification_type"] == "direct_message" for n in items)

    # SSE includes message.reaction event
    sse_res = c1.get(f"/api/chat/events?conversation_id={conv_id}&once=1")
    assert "event: message.reaction" in sse_res.get_data(as_text=True)
