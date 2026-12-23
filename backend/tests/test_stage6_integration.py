"""Stage 6 cross-stage security, CSRF, SSE recovery, and integration tests."""

from __future__ import annotations

import io
import json

from tests.test_stage1_communication import _login


def _parse_sse_events(raw_text: str) -> list[dict]:
    events = []
    current: dict[str, str] = {}
    for line in raw_text.splitlines():
        if not line.strip():
            if current:
                events.append(current)
                current = {}
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            current[key.strip()] = val.strip()
    if current:
        events.append(current)
    return events


def test_stage6_csrf_and_authorization_boundaries(db_app, monkeypatch):
    c_alice, alice, h_alice = _login(db_app, monkeypatch, sub="s6-a", email="a6@example.com", name="Alice6")
    c_bob, bob, h_bob = _login(db_app, monkeypatch, sub="s6-b", email="b6@example.com", name="Bob6")
    c_eve, eve, h_eve = _login(db_app, monkeypatch, sub="s6-e", email="e6@example.com", name="Eve6")

    # Unauthenticated access blocked
    anon = db_app.test_client()
    assert anon.get("/api/chat/conversations").status_code == 401
    assert anon.get("/api/communities/discover").status_code == 401
    assert anon.get("/api/chat/events?once=1").status_code == 401

    # Missing CSRF token rejected on mutation
    no_csrf = c_alice.post("/api/chat/conversations/direct", json={"target_user_id": bob["id"]})
    assert no_csrf.status_code == 403

    # Create DM between Alice and Bob
    dm_res = c_alice.post("/api/chat/conversations/direct", json={"target_user_id": bob["id"]}, headers=h_alice)
    assert dm_res.status_code == 201
    conv_id = dm_res.get_json()["data"]["conversation"]["id"]

    # Eve (non-member) cannot read, post, or stream Alice-Bob DM
    assert c_eve.get(f"/api/chat/conversations/{conv_id}/messages").status_code == 403
    assert c_eve.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "intrusion"},
        headers=h_eve,
    ).status_code == 403
    assert c_eve.get(f"/api/chat/events?conversation_id={conv_id}&once=1").status_code == 403

    # Non-admin cannot modify admin settings or upload opening sound
    assert c_alice.patch("/api/admin/settings", json={"opening_sound_enabled": True}, headers=h_alice).status_code == 403
    assert (
        c_alice.post(
            "/api/admin/settings/opening-sound/upload",
            data={"file": (io.BytesIO(b"ID3test"), "sound.mp3")},
            content_type="multipart/form-data",
            headers=h_alice,
        ).status_code
        == 403
    )

    # Public opening-sound endpoint exposes only non-sensitive playback fields
    pub = anon.get("/api/health/opening-sound")
    assert pub.status_code == 200
    sound = pub.get_json()["data"]["opening_sound"]
    assert set(sound.keys()) == {"enabled", "preset", "custom_audio_url", "custom_name", "volume", "supported_presets"}


def test_stage6_attachment_security_and_sse_recovery_without_duplicates(db_app, monkeypatch):
    c_alice, alice, h_alice = _login(db_app, monkeypatch, sub="s6-a2", email="a62@example.com", name="Alice62")
    c_bob, bob, h_bob = _login(db_app, monkeypatch, sub="s6-b2", email="b62@example.com", name="Bob62")

    grp_res = c_alice.post(
        "/api/chat/conversations/group",
        json={"group_name": "Stage 6 Group", "participant_ids": [bob["id"]]},
        headers=h_alice,
    )
    assert grp_res.status_code == 201
    conv_id = grp_res.get_json()["data"]["conversation"]["id"]

    # Reject unsafe attachment protocols and non-allowlisted GIF hosts
    bad_proto = c_alice.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "", "attachments": [{"type": "link", "url": "javascript:alert(1)"}]},
        headers=h_alice,
    )
    assert bad_proto.status_code == 400

    bad_gif = c_alice.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={
            "content": "",
            "attachments": [{"type": "gif", "provider": "giphy", "url": "https://evil.example.com/x.gif"}],
        },
        headers=h_alice,
    )
    assert bad_gif.status_code == 400

    # Send two valid messages
    m1 = c_alice.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "First message"},
        headers=h_alice,
    )
    assert m1.status_code == 201
    m2 = c_alice.post(
        f"/api/chat/conversations/{conv_id}/messages",
        json={"content": "Second message"},
        headers=h_alice,
    )
    assert m2.status_code == 201

    # Initial SSE fetch returns both message.created events
    sse1 = c_bob.get(f"/api/chat/events?conversation_id={conv_id}&once=1")
    assert sse1.status_code == 200
    events1 = _parse_sse_events(sse1.get_data(as_text=True))
    msg_events1 = [e for e in events1 if e.get("event") == "message.created"]
    assert len(msg_events1) == 2

    # Reconnect using Last-Event-ID from the last received event -> zero duplicates
    last_id = msg_events1[-1]["id"]
    sse2 = c_bob.get(
        f"/api/chat/events?conversation_id={conv_id}&once=1",
        headers={"Last-Event-ID": last_id},
    )
    assert sse2.status_code == 200
    events2 = _parse_sse_events(sse2.get_data(as_text=True))
    msg_events2 = [e for e in events2 if e.get("event") == "message.created"]
    assert len(msg_events2) == 0

    # Leaving the group revokes Bob's access immediately
    leave_res = c_bob.delete(f"/api/chat/conversations/{conv_id}/members/{bob['id']}", headers=h_bob)
    assert leave_res.status_code == 200
    assert c_bob.get(f"/api/chat/conversations/{conv_id}/messages").status_code == 403
    assert c_bob.get(f"/api/chat/events?conversation_id={conv_id}&once=1").status_code == 403
