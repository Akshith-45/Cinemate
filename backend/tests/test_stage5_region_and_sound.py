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
    from app.models import SYSTEM_SETTINGS_COLLECTION
    from app.services import cloudinary_service
    from app.utils.errors import AppError

    c_user, _, h_user = _login(db_app, monkeypatch, sub="s5-u", email="u@example.com", name="Regular User")
    c_admin, u_admin, h_admin = _login(db_app, monkeypatch, sub="s5-a", email="a@example.com", name="Admin User")

    with db_app.app_context():
        from bson import ObjectId

        mongo.get_db()[USER_COLLECTION].update_one(
            {"_id": ObjectId(u_admin["id"])},
            {"$set": {"role": "admin"}},
        )

    # Non-admin rejected across all admin opening-sound endpoints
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
    assert c_user.delete("/api/admin/settings/opening-sound/custom", headers=h_user).status_code == 403

    # Admin enables, selects preset & volume
    patch_res = c_admin.patch(
        "/api/admin/settings",
        json={
            "opening_sound_enabled": True,
            "opening_sound_preset": "theater_curtain",
            "opening_sound_volume": 0.45,
        },
        headers=h_admin,
    )
    assert patch_res.status_code == 200
    settings = patch_res.get_json()["data"]["settings"]
    assert settings["opening_sound_enabled"] is True
    assert settings["opening_sound_preset"] == "theater_curtain"
    assert settings["opening_sound_volume"] == 0.45

    # Invalid volume rejected
    bad_vol = c_admin.patch(
        "/api/admin/settings",
        json={"opening_sound_volume": 1.5},
        headers=h_admin,
    )
    assert bad_vol.status_code == 400

    pub_res = db_app.test_client().get("/api/health/opening-sound")
    assert pub_res.status_code == 200
    pub_sound = pub_res.get_json()["data"]["opening_sound"]
    assert pub_sound["enabled"] is True
    assert pub_sound["preset"] == "theater_curtain"
    assert pub_sound["volume"] == 0.45
    assert "cloudinary_public_id" not in pub_sound
    assert "updated_by" not in pub_sound

    # Reject unsafe SVG/executable uploads, wrong MIME, and oversized (> 256 KB) files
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

    oversized_wav = b"RIFF\x24\x00\x00\x00WAVE" + (b"\x00" * (256 * 1024 + 10))
    too_big = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(oversized_wav), "huge.wav")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert too_big.status_code == 400

    # Mock Cloudinary upload & destroy
    db_app.config["CLOUDINARY_CLOUD_NAME"] = "demo-cloud"
    db_app.config["CLOUDINARY_API_KEY"] = "demo-key"
    db_app.config["CLOUDINARY_API_SECRET"] = "demo-secret"

    upload_calls = []
    destroy_calls = []

    def fake_cloudinary_upload(file_obj, **kwargs):
        upload_calls.append(kwargs)
        idx = len(upload_calls)
        return {
            "secure_url": f"https://res.cloudinary.com/demo-cloud/video/upload/v{idx}/raid/opening-sounds/intro_{idx}.wav",
            "public_id": f"raid/opening-sounds/intro_{idx}",
        }

    def fake_cloudinary_destroy(public_id, **kwargs):
        destroy_calls.append((public_id, kwargs))
        return {"result": "ok"}

    monkeypatch.setattr(cloudinary_service.cloudinary.uploader, "upload", fake_cloudinary_upload)
    monkeypatch.setattr(cloudinary_service.cloudinary.uploader, "destroy", fake_cloudinary_destroy)

    # First valid WAV upload stores Cloudinary URL & public_id in MongoDB (no base64/binary)
    valid_wav = b"RIFF\x24\x00\x00\x00WAVEfmt "
    ok_up = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(valid_wav), "intro.wav", "audio/wav")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert ok_up.status_code == 200
    up_settings = ok_up.get_json()["data"]["settings"]
    assert up_settings["opening_sound_preset"] == "custom"
    assert up_settings["opening_sound_custom_url"].startswith("https://res.cloudinary.com/")
    assert up_settings["opening_sound_cloudinary_public_id"] == "raid/opening-sounds/intro_1"
    assert upload_calls[-1]["folder"] == "raid/opening-sounds"
    assert upload_calls[-1]["resource_type"] == "video"
    assert len(destroy_calls) == 0

    with db_app.app_context():
        raw_doc = mongo.get_db()[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"})
        assert "opening_sound_custom_data" not in raw_doc
        assert raw_doc["opening_sound_custom_url"].startswith("https://res.cloudinary.com/")
        assert raw_doc["opening_sound_cloudinary_public_id"] == "raid/opening-sounds/intro_1"

    # Failed replacement upload must NOT delete existing asset or overwrite metadata
    def failing_upload(*args, **kwargs):
        raise RuntimeError("Cloudinary network timeout")

    monkeypatch.setattr(cloudinary_service.cloudinary.uploader, "upload", failing_upload)
    fail_up = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(valid_wav), "intro2.wav", "audio/wav")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert fail_up.status_code == 502
    assert len(destroy_calls) == 0
    assert c_admin.get("/api/admin/settings").get_json()["data"]["settings"]["opening_sound_cloudinary_public_id"] == "raid/opening-sounds/intro_1"

    # Successful replacement upload deletes old Cloudinary asset AFTER updating MongoDB
    monkeypatch.setattr(cloudinary_service.cloudinary.uploader, "upload", fake_cloudinary_upload)
    valid_mp3 = b"ID3\x03\x00\x00\x00\x00\x00\x21TAG"
    rep_up = c_admin.post(
        "/api/admin/settings/opening-sound/upload",
        data={"file": (io.BytesIO(valid_mp3), "theme.mp3", "audio/mpeg")},
        content_type="multipart/form-data",
        headers=h_admin,
    )
    assert rep_up.status_code == 200
    assert rep_up.get_json()["data"]["settings"]["opening_sound_cloudinary_public_id"] == "raid/opening-sounds/intro_2"
    assert destroy_calls == [("raid/opening-sounds/intro_1", {"resource_type": "video", "invalidate": True})]

    # Delete custom audio succeeds even if Cloudinary destroy raises, and restores preset
    def failing_destroy(*args, **kwargs):
        raise RuntimeError("Cloudinary destroy error")

    monkeypatch.setattr(cloudinary_service.cloudinary.uploader, "destroy", failing_destroy)
    del_res = c_admin.delete("/api/admin/settings/opening-sound/custom?preset=soft_chord", headers=h_admin)
    assert del_res.status_code == 200
    del_settings = del_res.get_json()["data"]["settings"]
    assert del_settings["opening_sound_preset"] == "soft_chord"
    assert del_settings["opening_sound_custom_url"] is None
    assert del_settings["opening_sound_cloudinary_public_id"] is None
