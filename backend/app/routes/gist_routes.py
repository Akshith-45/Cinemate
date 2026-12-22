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
    allowed = {"humour_level", "language"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={k: "Unsupported query parameter." for k in unexpected},
        )
    meme_context: dict[str, object] = {}
    if "humour_level" in raw_args:
        level = ai_gist_service._normalize_humour_level(raw_args.get("humour_level"))
        if level is None:
            raise ValidationError(
                message="Validation failed",
                errors={"humour_level": "humour_level must be between 1 and 5 or Playful/Sarcastic/Spicy/Savage/Unhinged."},
            )
        meme_context["humour_level"] = level
    if "language" in raw_args:
        raw_lang = str(raw_args.get("language") or "").strip().lower()
        if raw_lang not in {"en", "hi", "hinglish", "english", "hindi"}:
            raise ValidationError(
                message="Validation failed",
                errors={"language": "language must be en, hi, or hinglish."},
            )
        meme_context["language"] = ai_gist_service._normalize_gist_language(raw_lang)

    gist_doc = ai_gist_service.get_or_generate_gist(
        g.current_user_id,
        force_regenerate=False,
        meme_context=meme_context or None,
    )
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
    meme_context: dict[str, object] = {}
    raw_body = request.get_json(silent=True)
    if isinstance(raw_body, dict) and raw_body:
        check_no_nosql_operators(raw_body, path="body")
        unexpected_body = sorted(set(raw_body.keys()) - {"humour_level", "language"})
        if unexpected_body:
            raise ValidationError(
                message="Validation failed",
                errors={k: "Unsupported field." for k in unexpected_body},
            )
        if "humour_level" in raw_body and raw_body.get("humour_level") is not None:
            level = ai_gist_service._normalize_humour_level(raw_body.get("humour_level"))
            if level is None:
                raise ValidationError(
                    message="Validation failed",
                    errors={"humour_level": "humour_level must be between 1 and 5 or Playful/Sarcastic/Spicy/Savage/Unhinged."},
                )
            meme_context["humour_level"] = level
        if "language" in raw_body and raw_body.get("language") is not None:
            raw_lang = str(raw_body.get("language") or "").strip().lower()
            if raw_lang not in {"en", "hi", "hinglish", "english", "hindi"}:
                raise ValidationError(
                    message="Validation failed",
                    errors={"language": "language must be en, hi, or hinglish."},
                )
            meme_context["language"] = ai_gist_service._normalize_gist_language(raw_lang)

    gist_doc = ai_gist_service.get_or_generate_gist(
        g.current_user_id,
        force_regenerate=True,
        meme_context=meme_context or None,
    )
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
