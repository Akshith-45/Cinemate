"""Tests for Phase 5.3: Competitive Movie Battles (Question Bank, Rooms, Anti-Cheat, Scoring)."""

from __future__ import annotations

from datetime import timedelta

from app.extensions import mongo
from app.models import QUIZ_ROOMS_COLLECTION, upsert_movie_feature
from app.models.user_model import utc_now


def _login_user(client, monkeypatch, *, sub: str, email: str, name: str, username: str):
    token_nonce_holder = {"nonce": ""}

    def fake_verify_oauth2_token(token, req, audience):
        return {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/avatar.png",
            "nonce": token_nonce_holder["nonce"],
        }

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify_oauth2_token,
    )
    init_res = client.get("/api/auth/google/init")
    init_data = init_res.get_json()["data"]
    token_nonce_holder["nonce"] = init_data["nonce"]
    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"token-{sub}", "state": init_data["state"]},
    )
    assert login_res.status_code in {200, 201}
    payload = login_res.get_json()["data"]
    csrf = payload["csrf_token"]
    u_res = client.patch(
        "/api/users/username",
        json={"username": username},
        headers={"X-CSRF-Token": csrf},
    )
    assert u_res.status_code == 200
    return u_res.get_json()["data"]["user"], csrf


def test_quiz_battle_lifecycle_anticheat_duplicate_answer_and_scoring(db_app, monkeypatch):
    client_host = db_app.test_client()
    client_friend = db_app.test_client()
    client_stranger = db_app.test_client()

    host, csrf_host = _login_user(
        client_host, monkeypatch, sub="qz-h", email="qzh@example.com", name="Host", username="qz_host"
    )
    friend, csrf_friend = _login_user(
        client_friend, monkeypatch, sub="qz-f", email="qzf@example.com", name="Friend", username="qz_friend"
    )
    _, _ = _login_user(
        client_stranger, monkeypatch, sub="qz-s", email="qzs@example.com", name="Stranger", username="qz_stranger"
    )

    with db_app.app_context():
        upsert_movie_feature(
            27205,
            "movie",
            feature_data={
                "title": "Inception",
                "release_year": 2010,
                "overview": "A skilled thief enters dreams to plant an idea inside a CEO's mind.",
                "genres": [{"id": 878, "name": "Science Fiction"}, {"id": 28, "name": "Action"}],
                "themes": ["Subconscious guilt and grief"],
                "directors": [{"id": 525, "name": "Christopher Nolan"}],
                "cast": [{"id": 6193, "name": "Leonardo DiCaprio", "character": "Dom Cobb"}],
            },
        )

    # Create a 3-question battle room inviting friend
    create_res = client_host.post(
        "/api/quizzes",
        json={
            "selected_movies": [{"tmdb_id": 27205, "media_type": "movie", "title": "Inception", "release_year": 2010}],
            "question_count": 3,
            "round_duration_seconds": 30,
            "difficulty": "mixed",
            "invited_user_ids": [friend["id"]],
        },
        headers={"X-CSRF-Token": csrf_host},
    )
    assert create_res.status_code == 201
    room = create_res.get_json()["data"]["room"]
    room_id = room["id"]
    assert room["status"] == "lobby"
    assert len(room["room_code"]) == 6

    # Invited friend received quiz_invite notification
    notifs = client_friend.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "quiz_invite" and n["related_resource_id"] == room_id for n in notifs)

    # Uninvited stranger cannot access private room (403)
    assert client_stranger.get(f"/api/quizzes/{room_id}").status_code == 403

    # Friend joins room
    join_res = client_friend.post(f"/api/quizzes/{room_id}/join", headers={"X-CSRF-Token": csrf_friend})
    assert join_res.status_code == 200
    assert len(join_res.get_json()["data"]["room"]["participants"]) == 2

    # Non-host cannot start (403)
    assert client_friend.post(f"/api/quizzes/{room_id}/start", headers={"X-CSRF-Token": csrf_friend}).status_code == 403

    # Host starts battle
    start_res = client_host.post(f"/api/quizzes/{room_id}/start", headers={"X-CSRF-Token": csrf_host})
    assert start_res.status_code == 200
    active_room = start_res.get_json()["data"]["room"]
    assert active_room["status"] == "active"
    assert active_room["current_round_index"] == 0
    # Anti-cheat: correct_index and explanation MUST NOT be exposed while active!
    assert "correct_index" not in active_room["current_question"]
    assert "explanation" not in active_room["current_question"]
    assert active_room["match_review"] is None

    # Play all 3 rounds: host answers index 0, friend answers index 1
    for r_idx in range(3):
        ans_host = client_host.post(
            f"/api/quizzes/{room_id}/answer",
            json={"round_index": r_idx, "selected_index": 0},
            headers={"X-CSRF-Token": csrf_host},
        )
        assert ans_host.status_code == 200
        # Duplicate answer in same round rejected (409)
        dup_host = client_host.post(
            f"/api/quizzes/{room_id}/answer",
            json={"round_index": r_idx, "selected_index": 0},
            headers={"X-CSRF-Token": csrf_host},
        )
        assert dup_host.status_code == 409

        ans_friend = client_friend.post(
            f"/api/quizzes/{room_id}/answer",
            json={"round_index": r_idx, "selected_index": 1},
            headers={"X-CSRF-Token": csrf_friend},
        )
        assert ans_friend.status_code == 200

    # Room is now completed, match_review reveals correct_index + explanation, host scored > 0
    final_room = client_host.get(f"/api/quizzes/{room_id}").get_json()["data"]["room"]
    assert final_room["status"] == "completed"
    assert len(final_room["match_review"]) == 3
    assert "correct_index" in final_room["match_review"][0]
    assert "explanation" in final_room["match_review"][0]
    host_p = next(p for p in final_room["participants"] if p["user_id"] == host["id"])
    assert host_p["score"] > 0

    # Late answer test on a fresh expired round
    room2 = client_host.post(
        "/api/quizzes",
        json={
            "selected_movies": [{"tmdb_id": 27205, "media_type": "movie", "title": "Inception"}],
            "question_count": 3,
        },
        headers={"X-CSRF-Token": csrf_host},
    ).get_json()["data"]["room"]
    client_host.post(f"/api/quizzes/{room2['id']}/start", headers={"X-CSRF-Token": csrf_host})
    with db_app.app_context():
        from bson import ObjectId
        mongo.get_db()[QUIZ_ROOMS_COLLECTION].update_one(
            {"_id": ObjectId(room2["id"])},
            {"$set": {"round_ends_at": utc_now() - timedelta(seconds=10)}},
        )
    late_res = client_host.post(
        f"/api/quizzes/{room2['id']}/answer",
        json={"round_index": 0, "selected_index": 0},
        headers={"X-CSRF-Token": csrf_host},
    )
    assert late_res.status_code == 400


def test_question_evidence_approval_near_duplicate_and_ai_fallback(db_app, monkeypatch):
    from app.models import QUIZ_QUESTIONS_COLLECTION, USER_COLLECTION
    from app.models.quiz_question_model import compute_question_id, is_near_duplicate_question, save_questions
    from app.services import quiz_question_service

    client_user = db_app.test_client()
    client_admin = db_app.test_client()
    user, csrf_user = _login_user(
        client_user, monkeypatch, sub="qa-u", email="qau@example.com", name="Player", username="qa_player"
    )
    admin, csrf_admin = _login_user(
        client_admin, monkeypatch, sub="qa-a", email="qaa@example.com", name="Admin", username="qa_admin"
    )
    with db_app.app_context():
        from bson import ObjectId

        mongo.get_db()[USER_COLLECTION].update_one({"_id": ObjectId(admin["id"])}, {"$set": {"role": "admin"}})
        upsert_movie_feature(
            157336,
            "movie",
            feature_data={
                "title": "Interstellar",
                "release_year": 2014,
                "overview": "A team of explorers travel through a wormhole in space to ensure humanity's survival.",
                "genres": [{"id": 12, "name": "Adventure"}, {"id": 878, "name": "Science Fiction"}],
                "directors": [{"id": 525, "name": "Christopher Nolan"}],
                "cast": [{"id": 10297, "name": "Matthew McConaughey", "character": "Cooper"}],
            },
        )

    # Mock Gemini returning one unsupported question (no matching evidence) and Groq failing
    monkeypatch.setattr(
        quiz_question_service,
        "_call_gemini_questions",
        lambda prompt: [
            {
                "question_text": "What secret code did Murph write on the chalkboard in Act 3?",
                "options": ["Omega-7", "Alpha-1", "Delta-9", "Gamma-4"],
                "correct_index": 0,
                "explanation": "Fabricated plot detail not in TMDB metadata.",
                "evidence": "Unverified fan theory claim",
                "difficulty": "hard",
                "category": "plot_details",
            }
        ],
    )
    monkeypatch.setattr(
        quiz_question_service,
        "_call_groq_questions",
        lambda prompt: (_ for _ in ()).throw(RuntimeError("Groq unavailable")),
    )

    with db_app.app_context():
        approved = quiz_question_service.ensure_questions_for_movies(
            [{"tmdb_id": 157336, "title": "Interstellar", "release_year": 2014}],
            target_count=3,
            difficulty="mixed",
        )
        assert len(approved) == 3
        assert all(q["status"] == "approved" and q.get("evidence") for q in approved)
        # Unsupported AI question must be pending, NEVER approved for active rooms
        pending = list(mongo.get_db()[QUIZ_QUESTIONS_COLLECTION].find({"tmdb_id": 157336, "status": "pending"}))
        assert len(pending) == 1
        pending_qid = pending[0]["question_id"]
        assert pending_qid not in {q["question_id"] for q in approved}

        # Duplicate & near-duplicate detection
        assert compute_question_id(157336, "movie", "What year did Interstellar premiere?") == compute_question_id(
            157336, "movie", "  what   year did Interstellar premiere  "
        )
        assert is_near_duplicate_question(
            ["In what theatrical release year did Interstellar premiere?"],
            "What theatrical release year did Interstellar premiere?",
        )
        dup_saved = save_questions(
            tmdb_id=157336,
            media_type="movie",
            title="Interstellar",
            questions=[
                {
                    "question_text": approved[0]["question_text"].rstrip("?") + "!",
                    "options": approved[0]["options"],
                    "correct_index": approved[0]["correct_index"],
                    "explanation": approved[0]["explanation"],
                    "evidence": approved[0]["evidence"],
                    "difficulty": approved[0]["difficulty"],
                    "category": approved[0]["category"],
                }
            ],
            source="tmdb_grounded",
            status="approved",
        )
        assert dup_saved == []

    # Non-admin user cannot view pending questions or approve/reject (403)
    assert client_user.get("/api/quizzes/questions/pending").status_code == 403
    assert (
        client_user.post(
            f"/api/quizzes/questions/{pending_qid}/review",
            json={"action": "approve"},
            headers={"X-CSRF-Token": csrf_user},
        ).status_code
        == 403
    )

    # Admin can list and reject/approve pending questions
    pend_res = client_admin.get("/api/quizzes/questions/pending")
    assert pend_res.status_code == 200
    assert any(q["question_id"] == pending_qid for q in pend_res.get_json()["data"]["items"])

    rev_res = client_admin.post(
        f"/api/quizzes/questions/{pending_qid}/review",
        json={"action": "reject", "reason": "Unsupported by TMDB metadata"},
        headers={"X-CSRF-Token": csrf_admin},
    )
    assert rev_res.status_code == 200
    assert rev_res.get_json()["data"]["question"]["status"] == "rejected"


def test_scoring_formula_concurrent_answers_expiration_rematch_and_history(db_app, monkeypatch):
    from bson import ObjectId

    client_host = db_app.test_client()
    client_friend = db_app.test_client()
    client_stranger = db_app.test_client()

    host, csrf_host = _login_user(
        client_host, monkeypatch, sub="sc-h", email="sch@example.com", name="Host", username="sc_host"
    )
    friend, csrf_friend = _login_user(
        client_friend, monkeypatch, sub="sc-f", email="scf@example.com", name="Friend", username="sc_friend"
    )
    _, csrf_stranger = _login_user(
        client_stranger, monkeypatch, sub="sc-s", email="scs@example.com", name="Stranger", username="sc_stranger"
    )

    with db_app.app_context():
        upsert_movie_feature(
            603,
            "movie",
            feature_data={
                "title": "The Matrix",
                "release_year": 1999,
                "overview": "A computer hacker learns about the true nature of his reality and his role in the war.",
                "genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"}],
                "directors": [{"id": 9339, "name": "Lana Wachowski"}],
                "cast": [{"id": 6384, "name": "Keanu Reeves", "character": "Neo"}],
            },
        )

    create_res = client_host.post(
        "/api/quizzes",
        json={
            "selected_movies": [{"tmdb_id": 603, "media_type": "movie", "title": "The Matrix", "release_year": 1999}],
            "question_count": 3,
            "round_duration_seconds": 30,
            "difficulty": "mixed",
            "invited_user_ids": [friend["id"]],
        },
        headers={"X-CSRF-Token": csrf_host},
    )
    assert create_res.status_code == 201
    room = create_res.get_json()["data"]["room"]
    room_id = room["id"]
    room_code = room["room_code"]

    # Uninvited stranger cannot join invite-only room even with room_code (403)
    assert (
        client_stranger.post(
            "/api/quizzes/join-by-code",
            json={"room_code": room_code},
            headers={"X-CSRF-Token": csrf_stranger},
        ).status_code
        == 403
    )

    # Friend joins, then reconnects idempotently
    assert client_friend.post(f"/api/quizzes/{room_id}/join", headers={"X-CSRF-Token": csrf_friend}).status_code == 200
    rejoin = client_friend.post(f"/api/quizzes/{room_id}/join", headers={"X-CSRF-Token": csrf_friend})
    assert rejoin.status_code == 200
    assert len(rejoin.get_json()["data"]["room"]["participants"]) == 2

    # Start match
    assert client_host.post(f"/api/quizzes/{room_id}/start", headers={"X-CSRF-Token": csrf_host}).status_code == 200

    # Round 0: Friend answers INCORRECT fast; Host answers CORRECT slower -> Host MUST score 100..120 > Friend 0
    r0_f = client_friend.post(
        f"/api/quizzes/{room_id}/answer",
        json={"round_index": 0, "selected_index": 2},
        headers={"X-CSRF-Token": csrf_friend},
    )
    assert r0_f.status_code == 200
    r0_h = client_host.post(
        f"/api/quizzes/{room_id}/answer",
        json={"round_index": 0, "selected_index": 0},
        headers={"X-CSRF-Token": csrf_host},
    )
    assert r0_h.status_code == 200
    # Both players' updates preserved & round auto-advanced to 1
    r0_room = r0_h.get_json()["data"]["room"]
    assert r0_room["current_round_index"] == 1
    host_score_r0 = next(p["score"] for p in r0_room["participants"] if p["user_id"] == host["id"])
    friend_score_r0 = next(p["score"] for p in r0_room["participants"] if p["user_id"] == friend["id"])
    assert 100 <= host_score_r0 <= 120
    assert friend_score_r0 == 0

    # Complete rounds 1 and 2
    for idx in (1, 2):
        assert (
            client_host.post(
                f"/api/quizzes/{room_id}/answer",
                json={"round_index": idx, "selected_index": 0},
                headers={"X-CSRF-Token": csrf_host},
            ).status_code
            == 200
        )
        assert (
            client_friend.post(
                f"/api/quizzes/{room_id}/answer",
                json={"round_index": idx, "selected_index": 1},
                headers={"X-CSRF-Token": csrf_friend},
            ).status_code
            == 200
        )

    # Completed match cannot be modified
    assert (
        client_host.post(f"/api/quizzes/{room_id}/next-round", headers={"X-CSRF-Token": csrf_host}).status_code == 400
    )
    assert client_host.post(f"/api/quizzes/{room_id}/cancel", headers={"X-CSRF-Token": csrf_host}).status_code == 400

    # Match history & leaderboard reflect completed match accurately
    hist = client_host.get("/api/quizzes/history").get_json()["data"]
    assert hist["summary"]["matches_played"] == 1
    assert hist["summary"]["wins"] == 1
    assert hist["summary"]["accuracy_pct"] == 100.0
    assert hist["summary"]["avg_response_time_ms"] is not None
    assert hist["items"][0]["result"] == "won"
    assert hist["items"][0]["opponents"][0]["user_id"] == friend["id"]

    lb = client_host.get("/api/quizzes/leaderboard").get_json()["data"]["items"]
    assert lb[0]["user_id"] == host["id"]
    assert lb[0]["wins"] == 1

    # Rematch creates a brand-new isolated room with zeroed scores
    rematch_res = client_host.post(f"/api/quizzes/{room_id}/rematch", headers={"X-CSRF-Token": csrf_host})
    assert rematch_res.status_code == 201
    rematch_room = rematch_res.get_json()["data"]["room"]
    assert rematch_room["id"] != room_id
    assert rematch_room["room_code"] != room_code
    assert rematch_room["status"] == "lobby"
    assert rematch_room["participants"][0]["score"] == 0

    # Expired lobby room transitions to cancelled and cannot be started
    with db_app.app_context():
        mongo.get_db()[QUIZ_ROOMS_COLLECTION].update_one(
            {"_id": ObjectId(rematch_room["id"])},
            {"$set": {"expires_at": utc_now() - timedelta(minutes=5)}},
        )
    exp_get = client_host.get(f"/api/quizzes/{rematch_room['id']}").get_json()["data"]["room"]
    assert exp_get["status"] == "cancelled"
    assert exp_get["cancel_reason"] == "expired"
    assert (
        client_host.post(
            f"/api/quizzes/{rematch_room['id']}/start", headers={"X-CSRF-Token": csrf_host}
        ).status_code
        == 400
    )
