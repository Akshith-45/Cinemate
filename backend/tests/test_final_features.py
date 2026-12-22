"""Tests for password auth, password reset, admin login, admin catalog/quiz/role, AI assistant, and Gist controls."""

from __future__ import annotations

from app.extensions import mongo
from app.models import USER_COLLECTION
from app.services import assistant_service, auth_service


def test_password_register_login_duplicate_and_reset(db_app):
    client = db_app.test_client()

    # 1. Register new user
    reg_res = client.post(
        "/api/auth/register",
        json={
            "username": "cine_fan1",
            "email": "fan1@example.com",
            "password": "Password123",
            "display_name": "Cine Fan",
        },
    )
    assert reg_res.status_code == 201
    reg_data = reg_res.get_json()["data"]
    assert reg_data["user"]["username"] == "cine_fan1"
    assert reg_data["user"]["role"] == "user"
    assert "password_hash" not in reg_data["user"]

    # Verify password is hashed in DB
    with db_app.app_context():
        user_doc = mongo.get_db()[USER_COLLECTION].find_one({"email": "fan1@example.com"})
        assert user_doc is not None
        assert user_doc["password_hash"] != "Password123"
        assert user_doc["password_hash"].startswith("pbkdf2:sha256:")

    # 2. Duplicate registration blocked
    dup_res = client.post(
        "/api/auth/register",
        json={
            "username": "CINE_FAN1",
            "email": "other@example.com",
            "password": "Password123",
        },
    )
    assert dup_res.status_code == 409

    # 3. Login with wrong password fails
    bad_login = client.post(
        "/api/auth/login",
        json={"identifier": "cine_fan1", "password": "WrongPassword1"},
    )
    assert bad_login.status_code == 401

    # 4. Login with email succeeds
    ok_login = client.post(
        "/api/auth/login",
        json={"identifier": "fan1@example.com", "password": "Password123"},
    )
    assert ok_login.status_code == 200

    # 5. Request password reset & confirm
    req_reset = client.post(
        "/api/auth/password-reset/request",
        json={"identifier": "fan1@example.com"},
    )
    assert req_reset.status_code == 200
    token = req_reset.get_json()["data"]["dev_reset_token"]
    assert token

    confirm_reset = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "NewPassword456"},
    )
    assert confirm_reset.status_code == 200

    # Old password no longer works; new password works
    old_try = client.post(
        "/api/auth/login",
        json={"identifier": "cine_fan1", "password": "Password123"},
    )
    assert old_try.status_code == 401
    new_try = client.post(
        "/api/auth/login",
        json={"identifier": "cine_fan1", "password": "NewPassword456"},
    )
    assert new_try.status_code == 200


def test_admin_login_rbac_catalog_and_role_management(db_app, monkeypatch):
    client = db_app.test_client()

    # Register ordinary user
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "regular_user",
            "email": "regular@example.com",
            "password": "Password123",
        },
    )
    assert reg.status_code == 201
    regular_id = reg.get_json()["data"]["user"]["id"]

    # Ordinary user cannot log in via /api/auth/admin/login
    denied = client.post(
        "/api/auth/admin/login",
        json={"identifier": "regular_user", "password": "Password123"},
    )
    assert denied.status_code == 403

    # Bootstrap admin securely server-side
    with db_app.app_context():
        auth_service.bootstrap_admin_user(
            username="root_admin",
            email="admin@cinemate.local",
            password="AdminPassword99",
        )

    admin_login = client.post(
        "/api/auth/admin/login",
        json={"identifier": "root_admin", "password": "AdminPassword99"},
    )
    assert admin_login.status_code == 200
    csrf_token = admin_login.get_json()["data"]["csrf_token"]
    assert admin_login.get_json()["data"]["user"]["role"] == "admin"

    # Update curated featured catalog
    monkeypatch.setattr(
        "app.services.tmdb_service.get_movie_details",
        lambda tid, **kw: {
            "id": int(tid),
            "title": "Inception",
            "release_date": "2010-07-16",
            "status": "Released",
            "poster_path": "/inception.jpg",
            "vote_average": 8.4,
            "popularity": 120.0,
            "genres": [{"id": 878, "name": "Science Fiction"}],
        },
    )
    inspected = client.get("/api/admin/catalog/inspect?tmdb_id=27205&media_type=movie")
    assert inspected.status_code == 200
    assert inspected.get_json()["data"]["title"] == "Inception"

    put_featured = client.put(
        "/api/admin/catalog/featured",
        headers={"X-CSRF-Token": csrf_token},
        json={
            "editor_picks": [
                {
                    "tmdb_id": 27205,
                    "media_type": "movie",
                    "title": "Inception",
                    "poster_path": "/inception.jpg",
                    "release_date": "2010-07-16",
                }
            ]
        },
    )
    assert put_featured.status_code == 200
    assert len(put_featured.get_json()["data"]["editor_picks"]) == 1

    public_curated = client.get("/api/movies/curated")
    assert public_curated.status_code == 200
    assert public_curated.get_json()["data"]["editor_picks"][0]["title"] == "Inception"

    # Admin quizzes list
    quizzes_res = client.get("/api/admin/quizzes")
    assert quizzes_res.status_code == 200

    # Role management with confirmation
    role_res = client.post(
        f"/api/admin/users/{regular_id}/role",
        headers={"X-CSRF-Token": csrf_token},
        json={"role": "admin", "confirm": True, "reason": "Test promotion"},
    )
    assert role_res.status_code == 200
    assert role_res.get_json()["data"]["user"]["role"] == "admin"


def test_ai_assistant_chat_and_fallback(db_app, monkeypatch):
    client = db_app.test_client()
    db_app.config["TMDB_ACCESS_TOKEN"] = "fake-tmdb"
    db_app.config["GEMINI_API_KEY"] = "fake-gemini"
    db_app.config["GROQ_API_KEY"] = "fake-groq"

    monkeypatch.setattr(
        "app.services.tmdb_service.search_movies",
        lambda **kw: {
            "results": [
                {
                    "id": 157336,
                    "title": "Interstellar",
                    "poster_path": "/interstellar.jpg",
                    "release_date": "2014-11-05",
                    "vote_average": 8.4,
                    "overview": "Space exploration epic.",
                }
            ]
        },
    )

    with db_app.app_context():
        ok = assistant_service.chat_with_assistant(
            "Recommend a space sci-fi movie",
            providers={
                "gemini": lambda prompt: {
                    "reply": "You should watch Interstellar for emotional hard sci-fi.",
                    "suggested_titles": [
                        {
                            "title": "Interstellar",
                            "media_type": "movie",
                            "year": 2014,
                            "reason": "Mind-bending relativity and score.",
                        }
                    ],
                },
                "groq": lambda prompt: (_ for _ in ()).throw(RuntimeError("unused")),
            },
        )
        assert ok["provider_used"] == "gemini"
        assert ok["provider_status"] == "success"
        assert ok["recommendations"][0]["tmdb_id"] == 157336

    # HTTP route with fallback when providers fail
    monkeypatch.setattr(
        "app.services.assistant_service._call_gemini_assistant",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("gemini down")),
    )
    monkeypatch.setattr(
        "app.services.assistant_service._call_groq_assistant",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("groq down")),
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.search_multi",
        lambda **kw: {
            "results": [
                {
                    "id": 27205,
                    "media_type": "movie",
                    "title": "Inception",
                    "poster_path": "/inception.jpg",
                    "release_date": "2010-07-16",
                    "vote_average": 8.4,
                    "overview": "Dream heist.",
                }
            ]
        },
    )
    res = client.post(
        "/api/assistant/chat",
        json={"message": "Inception"},
    )
    assert res.status_code == 200
    body = res.get_json()["data"]
    assert body["provider_status"] == "fallback"
    assert body["recommendations"][0]["title"] == "Inception"


def test_gist_humour_level_and_language_routes(db_app):
    client = db_app.test_client()
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "gist_tester",
            "email": "gist@example.com",
            "password": "Password123",
        },
    )
    csrf = reg.get_json()["data"]["csrf_token"]

    bad_level = client.post(
        "/api/gist/regenerate",
        headers={"X-CSRF-Token": csrf},
        json={"humour_level": 9, "language": "en"},
    )
    assert bad_level.status_code == 400

    ok_regen = client.post(
        "/api/gist/regenerate",
        headers={"X-CSRF-Token": csrf},
        json={"humour_level": 5, "language": "hinglish"},
    )
    assert ok_regen.status_code == 200
    gist = ok_regen.get_json()["data"]["gist"]
    assert gist is not None


def test_find_friends_excludes_admin_accounts(db_app):
    from app.services import social_service

    client = db_app.test_client()
    # Create normal user + another normal user + an admin account
    u1_res = client.post(
        "/api/auth/register",
        json={
            "username": "alice_cine",
            "email": "alice@example.com",
            "password": "Password123",
            "display_name": "Alice",
        },
    )
    assert u1_res.status_code == 201
    u1_id = u1_res.get_json()["data"]["user"]["id"]

    client.post(
        "/api/auth/register",
        json={
            "username": "bob_cine",
            "email": "bob@example.com",
            "password": "Password123",
            "display_name": "Bob",
        },
    )
    with db_app.app_context():
        auth_service.bootstrap_admin_user(
            username="cinemate_admin",
            email="admin@cinemate.local",
            password="AdminPassword99",
            display_name="CineMate Admin",
        )
        search_res = social_service.search_users(u1_id, query="cinemate_admin")
        assert all(u["username"] != "cinemate_admin" for u in search_res["items"])

        all_res = social_service.search_users(u1_id, query="")
        usernames = {u["username"] for u in all_res["items"]}
        assert "bob_cine" in usernames
        assert "cinemate_admin" not in usernames

        suggested = social_service.get_suggested_friends(u1_id)
        assert all(u["username"] != "cinemate_admin" for u in suggested["items"])


def test_ai_assistant_nl_catalog_fallback_discovers_movies(db_app, monkeypatch):
    client = db_app.test_client()
    db_app.config["TMDB_ACCESS_TOKEN"] = "fake-tmdb"

    monkeypatch.setattr(
        "app.services.assistant_service._call_gemini_assistant",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("gemini timeout")),
    )
    monkeypatch.setattr(
        "app.services.assistant_service._call_groq_assistant",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("groq timeout")),
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.search_multi",
        lambda **kw: {"results": []},
    )
    monkeypatch.setattr(
        "app.services.tmdb_service.discover_movies",
        lambda **kw: {
            "results": [
                {
                    "id": 27205,
                    "title": "Inception",
                    "poster_path": "/inception.jpg",
                    "release_date": "2010-07-16",
                    "vote_average": 8.4,
                    "overview": "Dream heist.",
                }
            ]
        },
    )

    res = client.post(
        "/api/assistant/chat",
        json={"message": "Recommend 4 mind-bending sci-fi thrillers"},
    )
    assert res.status_code == 200
    data = res.get_json()["data"]
    assert data["provider_status"] == "fallback"
    assert len(data["recommendations"]) == 1
    assert data["recommendations"][0]["title"] == "Inception"
