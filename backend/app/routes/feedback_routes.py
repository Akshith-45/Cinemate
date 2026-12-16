"""Authenticated recommendation feedback API routes (Phase 3.4)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth
from app.services import recommendation_feedback_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators, validate_json_body

feedback_bp = Blueprint("recommendation_feedback", __name__, url_prefix="/api")


def _feedback_rate_limit():
    return rate_limit(
        "recommendation_feedback_user",
        max_requests_config="RECOMMENDATIONS_RATE_LIMIT_MAX",
        window_config="RECOMMENDATIONS_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


@feedback_bp.get("/recommendations/feedback")
@require_auth
@_feedback_rate_limit()
def list_my_recommendation_feedback():
    """List the authenticated user's recommendation feedback records."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"feedback_type", "media_type", "limit", "skip"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={k: "Unsupported query parameter." for k in unexpected},
        )

    limit = int(request.args.get("limit", 100)) if request.args.get("limit") else 100
    skip = int(request.args.get("skip", 0)) if request.args.get("skip") else 0

    items = recommendation_feedback_service.list_user_feedback(
        g.current_user_id,
        feedback_type=request.args.get("feedback_type") or None,
        media_type=request.args.get("media_type") or None,
        limit=limit,
        skip=skip,
    )
    return success_response(data={"feedback": items})


@feedback_bp.put("/recommendations/feedback")
@require_auth
@_feedback_rate_limit()
def submit_my_recommendation_feedback():
    """Create or update feedback for a recommended movie or TV show."""
    payload = validate_json_body(
        request,
        required_fields={"tmdb_id", "feedback_type"},
        allowed_fields={"tmdb_id", "media_type", "feedback_type", "reason"},
    )
    saved = recommendation_feedback_service.submit_feedback(
        g.current_user_id,
        tmdb_id=payload["tmdb_id"],
        media_type=payload.get("media_type", "movie"),
        feedback_type=payload["feedback_type"],
        reason=payload.get("reason"),
    )
    return success_response(
        data={"feedback": saved},
        message="Recommendation feedback saved.",
    )


@feedback_bp.delete("/recommendations/feedback")
@require_auth
@_feedback_rate_limit()
def remove_my_recommendation_feedback():
    """Remove/reverse feedback for a recommended movie or TV show."""
    payload = validate_json_body(
        request,
        required_fields={"tmdb_id"},
        allowed_fields={"tmdb_id", "media_type"},
    )
    result = recommendation_feedback_service.remove_feedback(
        g.current_user_id,
        tmdb_id=payload["tmdb_id"],
        media_type=payload.get("media_type", "movie"),
    )
    return success_response(
        data=result,
        message="Recommendation feedback removed.",
    )
