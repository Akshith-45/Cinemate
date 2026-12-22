"""Stage 5 backend tests: Centralized India default region & admin opening sound."""

from __future__ import annotations

import io

from app.extensions import mongo
from app.models import USER_COLLECTION
from tests.test_stage1_communication import _login


def test_stage5_india_default_region_and_existing_preference_preservation(db_app, monkeypatch):
    # New Google user receives IN default country
    c1, u1, h1 = _login(db_app, monkeypatch, sub="s5-in1", email="in1@example.com", name="India Default")
    assert u1["preferred_country"] == "IN"

    # Manual country change persists across sessions
    upd = c1.put("/api/users/profile", json={"preferred_country": "GB"}, headers=h1)
    assert upd.status_code == 200
    assert upd.get_json()["data"]["user"]["preferred_country"] == "GB"
    me = c1.get("/api/auth/me").get_json()["data"]["user"]
    assert me["preferred_country"] == "GB"

    # Existing user with saved US preference is NOT overwritten on subsequent login
    c_us, u_us, _ = _login(db_app, monkeypatch, sub="s5-us1", email="us1@example.com", name="US User")
    with db_app.app_context():
        db = mongo.get_db()
        from bson import ObjectId

        db[USER_COLLECTION].update_one(
            {"_id": ObjectId(u_us["id"])},
            {"$set": {"preferred_country": "US"}},
        )
    me_us = c_us.get("/api/auth/me").get_json()["data"]["user"]
    assert me_us["preferred_country"] == "US"

    # New password-registered user also receives IN
    reg = db_app.test_client().post(
        "/api/auth/register",
        json={
            "username": "stage5_pw_user",
            "email": "s5pw@example.com",
            "password": "StrongPassword123!",
            "display_name": "Stage5 PW",
        },
    )
    assert reg.status_code == 201
    assert reg.get_json()["data"]["user"]["preferred_country"] == "IN"


def test_stage5_admin_opening_sound_rbac_presets_and_upload_validation(db_app, monkeypatch):
    c_user, _, h_user = _login(db_app, monkeypatch, sub="s5-u", email="u@example.com", name="Regular User")
    c_admin, u_admin, h_admin = _login(db_app, monkeypatch, sub="s5-a", email="a@example.com", name="Admin User")

    with db_app.app_context():
        from bson import ObjectId

        mongo.get_db()[USER_COLLECTION].update_one(
            {"_id": ObjectId(u_admin["id"])},
            {"$set": {"role": "admin"}},
        )

    # Non-admin rejected
    assert c_user.get("/api/admin/settings").status_code == 403
    assert c_user.patch("/api/admin/settings", json={"opening_sound_enabled": True}, headers=h_user).status_code == 403
    assert (
        c_user.post(
            "/api/admin/settings/opening-sound/upload",
            data={"file": (io.BytesIO(b"RIFF\x00\x00\x00\x00WAVE"), "chime.wav")},
            content_type="multipart/form-data",
            headers=h_user,
        ).status_code
        == 403
    )

    # Admin enables & selects preset
    patch_res = c_admin.patch(
        "/api/admin/settings",
        json={"opening_sound_enabled": True, "opening_sound_preset": "theater_curtain"},
        headers=h_admin,
    )
    assert patch_res.status_code == 200
    assert patch_res.get_json()["data"]["settings"]["opening_sound_enabled"] is True
    assert patch_res.get_json()["data"]["settings"]["opening_sound_preset"] == "theater_curtain"

    pub_res = db_app.test_client().get("/api/health/opening-sound")
    assert pub_res.status_code == 200
    pub_sound = pub_res.get_json()["data"]["opening_sound"]
    assert pub_sound["enabled"] is True
    assert pub_sound["preset"] == "theater_curtain"

    # Reject unsafe SVG/executable uploads
    bad_up = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(b"<svg onload=alert(1)>"), "evil.wav")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert bad_up.status_code == 400

    bad_ext = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(b"MZ\x90\x00"), "payload.exe")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert bad_ext.status_code == 400

    # Valid WAV upload succeeds
    valid_wav = b"RIFF\x24\x00\x00\x00WAVEfmt "
    ok_up = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(valid_wav), "intro.wav")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert ok_up.status_code == 200
    assert ok_up.get_json()["data"]["settings"]["opening_sound_preset"] == "custom"
    assert ok_up.get_json()["data"]["settings"]["opening_sound_custom_url"].startswith("data:audio/wav;base64,")
