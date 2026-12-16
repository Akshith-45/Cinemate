"""Competitive multiplayer movie quiz API routes (Phase 5.3)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth, require_roles
from app.models import find_pending_questions, record_admin_audit, review_question
from app.services import quiz_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

quiz_bp = Blueprint("quizzes", __name__, url_prefix="/api/quizzes")


@quiz_bp.get("")
@require_auth
@rate_limit("quizzes_list", default_max=60, default_window=60)
def list_my_quiz_rooms():
    """GET /api/quizzes - List quiz rooms hosted, joined, or invited to."""
    data = quiz_service.list_user_rooms(
        g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Quiz rooms retrieved.", status_code=200)


@quiz_bp.post("")
@require_auth
@rate_limit("quizzes_create", default_max=20, default_window=60)
def create_quiz_room():
    """POST /api/quizzes - Create a private invite-only movie battle room."""
    payload = validate_json_body(
        request,
        required_fields={"selected_movies"},
        allowed_fields={
            "selected_movies",
            "question_count",
            "round_duration_seconds",
            "difficulty",
            "invited_user_ids",
        },
    )
    room = quiz_service.create_room(g.current_user_id, payload)
    return success_response(data={"room": room}, message="Quiz room created.", status_code=201)


@quiz_bp.post("/join-by-code")
@require_auth
@rate_limit("quizzes_join", default_max=30, default_window=60)
def join_quiz_by_code():
    """POST /api/quizzes/join-by-code - Join a quiz room using its 6-character code."""
    payload = validate_json_body(request, required_fields={"room_code"}, allowed_fields={"room_code"})
    room = quiz_service.join_room(g.current_user_id, room_code=payload.get("room_code"))
    return success_response(data={"room": room}, message="Joined quiz room.", status_code=200)


@quiz_bp.get("/<room_id>")
@require_auth
@rate_limit("quizzes_poll", default_max=120, default_window=60)
def get_quiz_room(room_id: str):
    """GET /api/quizzes/<room_id> - Poll room state (anti-cheat filtered)."""
    room = quiz_service.get_room(g.current_user_id, room_id)
    return success_response(data={"room": room}, message="Quiz room retrieved.", status_code=200)


@quiz_bp.post("/<room_id>/join")
@require_auth
@rate_limit("quizzes_join", default_max=30, default_window=60)
def join_quiz_room(room_id: str):
    """POST /api/quizzes/<room_id>/join - Accept an invite and join a quiz room."""
    room = quiz_service.join_room(g.current_user_id, room_id=room_id)
    return success_response(data={"room": room}, message="Joined quiz room.", status_code=200)


@quiz_bp.post("/<room_id>/start")
@require_auth
@rate_limit("quizzes_write", default_max=20, default_window=60)
def start_quiz_room(room_id: str):
    """POST /api/quizzes/<room_id>/start - Start the battle (host only)."""
    room = quiz_service.start_room(g.current_user_id, room_id)
    return success_response(data={"room": room}, message="Movie battle started.", status_code=200)


@quiz_bp.post("/<room_id>/answer")
@require_auth
@rate_limit("quizzes_answer", default_max=60, default_window=60)
def submit_quiz_answer(room_id: str):
    """POST /api/quizzes/<room_id>/answer - Submit an answer for the active round."""
    payload = validate_json_body(
        request,
        required_fields={"round_index", "selected_index"},
        allowed_fields={"round_index", "selected_index"},
    )
    room = quiz_service.submit_answer(
        g.current_user_id,
        room_id,
        round_index=payload.get("round_index"),
        selected_index=payload.get("selected_index"),
    )
    return success_response(data={"room": room}, message="Answer recorded.", status_code=200)


@quiz_bp.post("/<room_id>/next-round")
@require_auth
@rate_limit("quizzes_write", default_max=40, default_window=60)
def advance_quiz_round(room_id: str):
    """POST /api/quizzes/<room_id>/next-round - Advance to next round or complete."""
    room = quiz_service.advance_round(g.current_user_id, room_id)
    return success_response(data={"room": room}, message="Round advanced.", status_code=200)


@quiz_bp.post("/<room_id>/cancel")
@require_auth
@rate_limit("quizzes_write", default_max=20, default_window=60)
def cancel_quiz_room(room_id: str):
    """POST /api/quizzes/<room_id>/cancel - Cancel a lobby or active room (host only)."""
    room = quiz_service.cancel_room(g.current_user_id, room_id)
    return success_response(data={"room": room}, message="Quiz room cancelled.", status_code=200)


@quiz_bp.post("/<room_id>/rematch")
@require_auth
@rate_limit("quizzes_create", default_max=20, default_window=60)
def rematch_quiz_room(room_id: str):
    """POST /api/quizzes/<room_id>/rematch - Create an isolated rematch room."""
    room = quiz_service.rematch_room(g.current_user_id, room_id)
    return success_response(data={"room": room}, message="Rematch room created.", status_code=201)


@quiz_bp.get("/history")
@require_auth
@rate_limit("quizzes_list", default_max=60, default_window=60)
def get_quiz_history():
    """GET /api/quizzes/history - Return completed match history and accuracy/speed stats."""
    data = quiz_service.get_match_history(
        g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Quiz match history retrieved.", status_code=200)


@quiz_bp.get("/leaderboard")
@require_auth
@rate_limit("quizzes_list", default_max=60, default_window=60)
def get_quiz_leaderboard():
    """GET /api/quizzes/leaderboard - Return competitive multiplayer quiz leaderboard."""
    data = quiz_service.get_quiz_leaderboard(limit=request.args.get("limit", 20))
    return success_response(data=data, message="Quiz leaderboard retrieved.", status_code=200)


@quiz_bp.get("/questions/pending")
@require_auth
@require_roles("admin")
@rate_limit("quizzes_admin", default_max=60, default_window=60)
def list_pending_quiz_questions():
    """GET /api/quizzes/questions/pending - List unverified questions awaiting review (admin only)."""
    items = find_pending_questions(limit=int(request.args.get("limit", 50) or 50))
    serialized = [
        {
            "question_id": q.get("question_id"),
            "tmdb_id": q.get("tmdb_id"),
            "movie_title": q.get("movie_title"),
            "question_text": q.get("question_text"),
            "options": q.get("options"),
            "correct_index": q.get("correct_index"),
            "evidence": q.get("evidence"),
            "source": q.get("source"),
            "status": q.get("status"),
            "validation_status": q.get("validation_status"),
        }
        for q in items
    ]
    return success_response(data={"items": serialized}, message="Pending quiz questions retrieved.", status_code=200)


@quiz_bp.post("/questions/<question_id>/review")
@require_auth
@require_roles("admin")
@rate_limit("quizzes_admin", default_max=60, default_window=60)
def review_quiz_question(question_id: str):
    """POST /api/quizzes/questions/<question_id>/review - Approve or reject a question (admin only)."""
    payload = validate_json_body(
        request,
        required_fields={"action"},
        allowed_fields={"action", "reason"},
    )
    updated = review_question(
        question_id,
        reviewer_id=g.current_user_id,
        action=payload.get("action"),
        reason=payload.get("reason", ""),
    )
    record_admin_audit(
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
        action=f"quiz_question_{updated.get('status')}",
        target_type="quiz_question",
        target_id=question_id,
        reason=payload.get("reason", ""),
    )
    return success_response(
        data={
            "question": {
                "question_id": updated.get("question_id"),
                "status": updated.get("status"),
                "validation_status": updated.get("validation_status"),
                "reviewed_by": updated.get("reviewed_by"),
            }
        },
        message="Quiz question reviewed.",
        status_code=200,
    )
