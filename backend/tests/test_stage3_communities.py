"""Stage 3 backend tests: Communities, roles, private access, channels, and SSE."""

from __future__ import annotations

from tests.test_stage1_communication import _login


def test_stage3_public_community_discovery_join_leave_and_channel_isolation(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s3-o1", email="o1@example.com", name="Owner One")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s3-m1", email="m1@example.com", name="Member One")

    # Create public community
    res = c1.post(
        "/api/communities",
        json={"name": "Sci-Fi Vault", "description": "Hard sci-fi films", "visibility": "public"},
        headers=h1,
    )
    assert res.status_code == 201
    comm = res.get_json()["data"]["community"]
    comm_id = comm["id"]
    assert len(comm["channels"]) == 2
    general_id = comm["channels"][0]["id"]

    # Community channels must NOT appear in DM list
    dm_list = c1.get("/api/chat/conversations").get_json()["data"]["items"]
    assert all(item["id"] != general_id for item in dm_list)

    # Non-member cannot access channel messages before joining
    assert c2.get(f"/api/chat/conversations/{general_id}/messages").status_code == 403

    # Discover public community
    disc = c2.get("/api/communities/discover?q=Sci-Fi").get_json()["data"]["items"]
    assert any(c["id"] == comm_id for c in disc)

    # Join public community
    join_res = c2.post(f"/api/communities/{comm_id}/join", headers=h2)
    assert join_res.status_code == 200
    assert join_res.get_json()["data"]["community"]["member_count"] == 2

    # Send message in #general and verify SSE delivery
    msg_res = c2.post(
        f"/api/chat/conversations/{general_id}/messages",
        json={"content": "Arrival is peak sci-fi"},
        headers=h2,
    )
    assert msg_res.status_code == 201
    sse_res = c1.get(f"/api/chat/events?conversation_id={general_id}&once=1")
    assert sse_res.status_code == 200
    assert "event: message.created" in sse_res.get_data(as_text=True)

    # Leave community
    assert c2.post(f"/api/communities/{comm_id}/leave", headers=h2).status_code == 200
    assert c2.get(f"/api/chat/conversations/{general_id}/messages").status_code == 403


def test_stage3_private_community_requests_roles_and_channel_management(db_app, monkeypatch):
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s3-po", email="po@example.com", name="Priv Owner")
    c2, u2, h2 = _login(db_app, monkeypatch, sub="s3-pm", email="pm@example.com", name="Priv Mod")
    c3, u3, h3 = _login(db_app, monkeypatch, sub="s3-pg", email="pg@example.com", name="Priv Guest")

    res = c1.post(
        "/api/communities",
        json={"name": "Secret Critics", "description": "Invite only", "visibility": "private"},
        headers=h1,
    )
    assert res.status_code == 201
    comm = res.get_json()["data"]["community"]
    comm_id = comm["id"]
    general_id = comm["channels"][0]["id"]

    # Private community must NOT leak in discovery or details or SSE to non-members
    disc = c3.get("/api/communities/discover?q=Secret").get_json()["data"]["items"]
    assert all(c["id"] != comm_id for c in disc)
    assert c3.get(f"/api/communities/{comm_id}").status_code == 403
    assert c3.post(f"/api/communities/{comm_id}/join", headers=h3).status_code == 403
    assert c3.get(f"/api/chat/events?conversation_id={general_id}&once=1").status_code == 403

    # Owner invites u2 and promotes to moderator
    assert c1.post(f"/api/communities/{comm_id}/invite", json={"user_id": u2["id"]}, headers=h1).status_code == 200
    assert c1.patch(f"/api/communities/{comm_id}/members/{u2['id']}", json={"role": "moderator"}, headers=h1).status_code == 200

    # u3 requests membership -> owner notified
    req_res = c3.post(f"/api/communities/{comm_id}/requests", headers=h3)
    assert req_res.status_code == 201
    req_id = req_res.get_json()["data"]["request"]["id"]
    notifs_owner = c1.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "community_request" for n in notifs_owner)

    # Moderator approves u3 -> u3 notified & gains channel access
    app_res = c2.post(f"/api/communities/{comm_id}/requests/{req_id}", json={"action": "approve"}, headers=h2)
    assert app_res.status_code == 200
    assert c3.get(f"/api/chat/conversations/{general_id}/messages").status_code == 200
    notifs_guest = c3.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "community_request_approved" for n in notifs_guest)

    # Moderator can create & delete channel, cannot edit community settings or delete community
    ch_res = c2.post(f"/api/communities/{comm_id}/channels", json={"name": "spoilers", "description": "Spoiler zone"}, headers=h2)
    assert ch_res.status_code == 201
    ch_id = ch_res.get_json()["data"]["channel"]["id"]
    assert c2.patch(f"/api/communities/{comm_id}", json={"name": "Hacked"}, headers=h2).status_code == 403
    assert c2.delete(f"/api/communities/{comm_id}", headers=h2).status_code == 403

    # Moderator removes regular member u3 and deletes #spoilers
    assert c2.delete(f"/api/communities/{comm_id}/members/{u3['id']}", headers=h2).status_code == 200
    assert c2.delete(f"/api/communities/{comm_id}/channels/{ch_id}", headers=h2).status_code == 200

    # Owner deletes community
    assert c1.delete(f"/api/communities/{comm_id}", headers=h1).status_code == 200
