"""Authenticated achievements, monthly challenges, and friend leaderboard API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth
from app.services import achievement_service, challenge_service, leaderboard_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response

achievement_bp = Blueprint("achievements", __name__, url_prefix="/api")


@achievement_bp.get("/achievements")
@require_auth
@rate_limit("achievements_read", default_max=60, default_window=60)
def get_my_achievements():
    """GET /api/achievements - Retrieve authenticated user's badges and progress."""
    data = achievement_service.get_user_achievements(g.current_user_id, viewer_id=g.current_user_id)
    return success_response(data=data, message="Achievements retrieved.", status_code=200)


@achievement_bp.post("/achievements/reconcile")
@require_auth
@rate_limit("achievements_reconcile", default_max=15, default_window=60)
def reconcile_my_achievements():
    """POST /api/achievements/reconcile - Recalculate achievements and return newly unlocked badges."""
    data = achievement_service.evaluate_user_achievements(g.current_user_id)
    challenge_service.evaluate_user_challenges(g.current_user_id)
    return success_response(data=data, message="Achievements reconciled.", status_code=200)


@achievement_bp.get("/users/<user_id>/achievements")
@require_auth
@rate_limit("achievements_read", default_max=60, default_window=60)
def get_user_achievements_by_id(user_id: str):
    """GET /api/users/<user_id>/achievements - Retrieve user achievements respecting privacy."""
    data = achievement_service.get_user_achievements(user_id, viewer_id=g.current_user_id)
    return success_response(data=data, message="User achievements retrieved.", status_code=200)


@achievement_bp.get("/challenges")
@require_auth
@rate_limit("challenges_read", default_max=60, default_window=60)
def get_monthly_challenges():
    """GET /api/challenges - List active monthly challenges and completed history."""
    data = challenge_service.list_user_challenges(g.current_user_id)
    return success_response(data=data, message="Challenges retrieved.", status_code=200)


@achievement_bp.post("/challenges/<challenge_id>/join")
@require_auth
@rate_limit("challenges_write", default_max=30, default_window=60)
def join_monthly_challenge(challenge_id: str):
    """POST /api/challenges/<challenge_id>/join - Join an active monthly challenge."""
    data = challenge_service.join_challenge(g.current_user_id, challenge_id)
    return success_response(data=data, message="Joined monthly challenge.", status_code=201)


@achievement_bp.get("/leaderboards")
@require_auth
@rate_limit("leaderboards_read", default_max=45, default_window=60)
def get_leaderboards():
    """GET /api/leaderboards - Friend leaderboard across achievement and challenge categories."""
    data = leaderboard_service.get_friends_leaderboard(
        g.current_user_id,
        category=request.args.get("category", "achievement_points"),
        scope=request.args.get("scope", "all_time"),
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Leaderboard retrieved.", status_code=200)
