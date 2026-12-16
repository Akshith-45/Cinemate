"""Authenticated private cinematic personality & Gist API routes (Phase 3.4)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import ensure_ownership, require_auth
from app.services import ai_gist_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators, validate_object_id

gist_bp = Blueprint("gist", __name__, url_prefix="/api")


def _gist_rate_limit():
    return rate_limit(
        "gist_user",
        max_requests_config="GIST_RATE_LIMIT_MAX",
        window_config="GIST_RATE_LIMIT_WINDOW_SECONDS",
        default_max=30,
        default_window=60,
    )


@gist_bp.get("/gist")
@require_auth
@_gist_rate_limit()
def get_my_gist():
    """Retrieve or generate the authenticated user's private cinematic Gist."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    if raw_args:
        raise ValidationError(
            message="Validation failed",
            errors={k: "Unsupported query parameter." for k in sorted(raw_args.keys())},
        )
    gist_doc = ai_gist_service.get_or_generate_gist(g.current_user_id, force_regenerate=False)
    return success_response(data={"gist": gist_doc})


@gist_bp.post("/gist/regenerate")
@require_auth
@_gist_rate_limit()
def regenerate_my_gist():
    """Force regeneration of the authenticated user's private cinematic Gist."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    if raw_args:
        raise ValidationError(
            message="Validation failed",
            errors={k: "Unsupported query parameter." for k in sorted(raw_args.keys())},
        )
    gist_doc = ai_gist_service.get_or_generate_gist(g.current_user_id, force_regenerate=True)
    return success_response(
        data={"gist": gist_doc},
        message="Cinematic Gist regenerated.",
    )


@gist_bp.get("/users/<user_id>/gist")
@require_auth
@_gist_rate_limit()
def get_user_gist_route(user_id: str):
    """Retrieve private cinematic Gist for a user (owner only; never public)."""
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    gist_doc = ai_gist_service.get_or_generate_gist(oid, force_regenerate=False)
    return success_response(data={"gist": gist_doc})


@gist_bp.get("/users/<user_id>/profile-gist")
@require_auth
@_gist_rate_limit()
def get_public_profile_gist_route(user_id: str):
    """Retrieve stored Cinematic Gist for a user profile with strict backend privacy checks."""
    result = ai_gist_service.get_profile_gist(user_id, viewer_user_id=g.current_user_id)
    return success_response(data=result, message="Profile Gist retrieved.", status_code=200)
