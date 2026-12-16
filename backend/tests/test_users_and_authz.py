"""Integration tests for profile validation, uploads, CSRF, RBAC, and ownership."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from app.extensions import mongo
from app.models import USER_COLLECTION
from tests.conftest import make_test_image_bytes


def _authenticate_test_user(
    client,
    monkeypatch,
    *,
    sub: str,
    email: str,
    name: str = "Test User",
) -> tuple[dict, str]:
    init_res = client.get("/api/auth/google/init")
    data = init_res.get_json()["data"]
    state, nonce = data["state"], data["nonce"]

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "",
            "iss": "https://accounts.google.com",
            "aud": "test-google-client-id.apps.googleusercontent.com",
            "exp": (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
            "nonce": nonce,
        },
    )
    login_res = client.post("/api/auth/google", json={"id_token": "tok", "state": state})
    assert login_res.status_code in (200, 201)
    payload = login_res.get_json()["data"]
    return payload["user"], payload["csrf_token"]


def test_unauthenticated_access_rejected(db_client):
    assert db_client.get("/api/auth/me").status_code == 401
    assert db_client.get("/api/users/profile").status_code == 401
    assert db_client.put("/api/users/profile", json={"display_name": "X"}).status_code == 401
    assert db_client.patch("/api/users/username", json={"username": "valid_user"}).status_code == 401
    assert db_client.patch("/api/users/privacy", json={"profile_visibility": "private"}).status_code == 401
    assert db_client.post("/api/users/profile-picture").status_code == 401
    assert db_client.delete("/api/users/profile-picture").status_code == 401
    assert db_client.get("/api/admin/settings").status_code == 401


def test_csrf_protection_enforced_on_state_changing_requests(db_client, monkeypatch):
    _, csrf = _authenticate_test_user(
        db_client,
        monkeypatch,
        sub="sub-csrf",
        email="csrf@example.com",
    )

    # Missing X-CSRF-Token header
    no_csrf = db_client.put("/api/users/profile", json={"display_name": "Updated"})
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Mismatched X-CSRF-Token header
    bad_csrf = db_client.put(
        "/api/users/profile",
        json={"display_name": "Updated"},
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert bad_csrf.status_code == 403

    # Valid X-CSRF-Token succeeds
    ok_res = db_client.put(
        "/api/users/profile",
        json={"display_name": "  Updated   Name  ", "bio": "<b>Hello</b>"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["data"]["user"]["display_name"] == "Updated Name"
    assert "<b>" not in ok_res.get_json()["data"]["user"]["bio"]


def test_duplicate_case_insensitive_and_invalid_usernames(db_app, monkeypatch):
    client_a = db_app.test_client()
    _, csrf_a = _authenticate_test_user(
        client_a,
        monkeypatch,
        sub="sub-user-a",
        email="usera@example.com",
    )

    # Invalid username returns structured Validation failed payload
    invalid_res = client_a.patch(
        "/api/users/username",
        json={"username": "admin"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert invalid_res.status_code == 400
    invalid_body = invalid_res.get_json()
    assert invalid_body["success"] is False
    assert invalid_body["message"] == "Validation failed"
    assert "username" in invalid_body["errors"]

    # User A claims CineFan_1
    ok_res = client_a.patch(
        "/api/users/username",
        json={"username": "CineFan_1"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["data"]["user"]["onboarding_completed"] is True

    # User B tries cinefan_1 (different case) -> rejected with 409
    client_b = db_app.test_client()
    _, csrf_b = _authenticate_test_user(
        client_b,
        monkeypatch,
        sub="sub-user-b",
        email="userb@example.com",
    )

    avail_res = client_b.get("/api/users/username-available?username=cinefan_1")
    assert avail_res.status_code == 200
    assert avail_res.get_json()["data"]["available"] is False

    dup_res = client_b.patch(
        "/api/users/username",
        json={"username": "cinefan_1"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert dup_res.status_code == 409
    dup_body = dup_res.get_json()
    assert dup_body["success"] is False
    assert dup_body["errors"]["username"] == "Username already exists"


def test_profile_picture_upload_validation_and_cloudinary_flow(db_client, monkeypatch):
    _, csrf = _authenticate_test_user(
        db_client,
        monkeypatch,
        sub="sub-img",
        email="img@example.com",
    )

    deleted_public_ids = []
    monkeypatch.setattr(
        "app.services.user_service.upload_profile_image",
        lambda raw_bytes, user_id: {
            "secure_url": f"https://res.cloudinary.com/demo/image/upload/user_{user_id}.png",
            "public_id": f"cinemate/profile_pictures/user_{user_id}",
        },
    )
    monkeypatch.setattr(
        "app.services.user_service.delete_profile_image",
        lambda public_id: deleted_public_ids.append(public_id),
    )

    # Reject executable disguised as png
    bad_upload = db_client.post(
        "/api/users/profile-picture",
        data={"image": (io.BytesIO(b"MZ\x90\x00not-an-image"), "malware.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_upload.status_code == 400
    assert "image" in bad_upload.get_json()["errors"]

    # Reject oversized upload (> 1 MB configured in db_app)
    huge_payload = make_test_image_bytes("PNG") + (b"\x00" * (1024 * 1024 + 64))
    oversized_upload = db_client.post(
        "/api/users/profile-picture",
        data={"image": (io.BytesIO(huge_payload), "big.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert oversized_upload.status_code == 400

    # Valid PNG upload succeeds
    valid_png = make_test_image_bytes("PNG")
    good_upload = db_client.post(
        "/api/users/profile-picture",
        data={"image": (io.BytesIO(valid_png), "avatar.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert good_upload.status_code == 200
    assert "res.cloudinary.com" in good_upload.get_json()["data"]["user"]["profile_picture_url"]

    # Delete profile picture removes Cloudinary asset and clears URL
    del_res = db_client.delete("/api/users/profile-picture", headers={"X-CSRF-Token": csrf})
    assert del_res.status_code == 200
    assert del_res.get_json()["data"]["user"]["profile_picture_url"] == ""
    assert len(deleted_public_ids) == 1


def test_ownership_privacy_and_admin_rbac(db_app, monkeypatch):
    client_user = db_app.test_client()
    user_a, csrf_a = _authenticate_test_user(
        client_user,
        monkeypatch,
        sub="sub-owner-a",
        email="ownera@example.com",
    )

    client_other = db_app.test_client()
    user_b, csrf_b = _authenticate_test_user(
        client_other,
        monkeypatch,
        sub="sub-owner-b",
        email="ownerb@example.com",
    )

    # User B makes profile private
    priv_res = client_other.patch(
        "/api/users/privacy",
        json={"profile_visibility": "private", "show_watchlist": False},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert priv_res.status_code == 200

    # User A viewing User B's profile does not receive private fields like email
    view_b = client_user.get(f"/api/users/{user_b['id']}")
    assert view_b.status_code == 200
    viewed_user = view_b.get_json()["data"]["user"]
    assert "email" not in viewed_user
    assert viewed_user["profile_visibility"] == "private"

    # User A cannot edit User B's profile
    hack_res = client_user.put(
        f"/api/users/{user_b['id']}/profile",
        json={"display_name": "Hacked"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert hack_res.status_code == 403
    assert hack_res.get_json()["error"]["code"] == "FORBIDDEN_OWNERSHIP"

    # Regular user cannot access or change admin settings
    assert client_user.get("/api/admin/settings").status_code == 403
    assert (
        client_user.patch(
            "/api/admin/settings",
            json={"maintenance_mode": True},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 403
    )

    # Promote User A to admin in DB and verify admin endpoints succeed
    db = mongo.get_db()
    from bson import ObjectId

    db[USER_COLLECTION].update_one({"_id": ObjectId(user_a["id"])}, {"$set": {"role": "admin"}})
    admin_get = client_user.get("/api/admin/settings")
    assert admin_get.status_code == 200

    admin_patch = client_user.patch(
        "/api/admin/settings",
        json={"maintenance_mode": True},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert admin_patch.status_code == 200
    assert admin_patch.get_json()["data"]["settings"]["maintenance_mode"] is True


def test_mass_assignment_nosql_injection_and_payload_limit(db_app, db_client, monkeypatch):
    _, csrf = _authenticate_test_user(
        db_client,
        monkeypatch,
        sub="sub-sec-checks",
        email="seccheck@example.com",
    )

    # Mass assignment of protected fields (role, account_status) is rejected
    mass_res = db_client.put(
        "/api/users/profile",
        json={"role": "admin"},
        headers={"X-CSRF-Token": csrf},
    )
    assert mass_res.status_code == 400
    assert "role" in mass_res.get_json()["errors"]

    # NoSQL operator injection in JSON payload is rejected
    nosql_res = db_client.put(
        "/api/users/profile",
        json={"display_name": {"$ne": ""}},
        headers={"X-CSRF-Token": csrf},
    )
    assert nosql_res.status_code == 400

    # Request exceeding MAX_CONTENT_LENGTH returns 413 PAYLOAD_TOO_LARGE
    db_app.config["MAX_CONTENT_LENGTH"] = 256
    large_res = db_client.put(
        "/api/users/profile",
        json={"bio": "x" * 1024},
        headers={"X-CSRF-Token": csrf},
    )
    assert large_res.status_code == 413
    assert large_res.get_json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
