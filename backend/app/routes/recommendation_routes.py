"""Authenticated content-based recommendation API routes (Phase 3, Step 3.3)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import ensure_ownership, require_auth
from app.services import (
    collaborative_service,
    compatibility_service,
    hidden_gems_service,
    homepage_service,
    recommendation_service,
)
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators, validate_object_id, validate_tmdb_id

recommendation_bp = Blueprint("recommendations", __name__, url_prefix="/api")

_ALLOWED_QUERY_PARAMS = {
    "media_type",
    "include_watched",
    "rewatch_only",
    "genre",
    "min_year",
    "max_year",
    "language",
    "exclude_tmdb_ids",
    "explicit_weight",
    "behavioural_weight",
    "diversity_strength",
    "novelty_strength",
    "content_weight",
    "collaborative_weight",
    "page",
    "limit",
}


def _recommendation_rate_limit():
    return rate_limit(
        "recommendations_user",
        max_requests_config="RECOMMENDATIONS_RATE_LIMIT_MAX",
        window_config="RECOMMENDATIONS_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


def _parse_bool_arg(name: str, default: bool = False) -> bool:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    raise ValidationError(
        message="Validation failed",
        errors={name: "Must be a boolean ('true' or 'false')."},
    )


def _parse_int_arg(name: str, default: int | None = None) -> int | None:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(
            message="Validation failed",
            errors={name: "Must be an integer."},
        ) from exc


def _parse_float_arg(name: str) -> float | None:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise ValidationError(
            message="Validation failed",
            errors={name: "Must be a valid number."},
        ) from exc


def _parse_exclude_ids() -> list[int]:
    raw = request.args.get("exclude_tmdb_ids")
    if not raw or not raw.strip():
        return []
    ids: list[int] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        ids.append(validate_tmdb_id(cleaned, "exclude_tmdb_ids"))
    return ids


def _extract_recommendation_kwargs(*, force_rewatch: bool = False) -> dict:
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    unexpected = sorted(set(raw_args.keys()) - _ALLOWED_QUERY_PARAMS)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )

    include_watched = True if force_rewatch else _parse_bool_arg("include_watched", default=False)
    rewatch_only = True if force_rewatch else _parse_bool_arg("rewatch_only", default=False)

    return {
        "media_type": request.args.get("media_type", "all"),
        "include_watched": include_watched,
        "rewatch_only": rewatch_only,
        "genre": request.args.get("genre") or None,
        "min_year": _parse_int_arg("min_year"),
        "max_year": _parse_int_arg("max_year"),
        "language": request.args.get("language") or None,
        "exclude_tmdb_ids": _parse_exclude_ids(),
        "explicit_weight": _parse_float_arg("explicit_weight"),
        "behavioural_weight": _parse_float_arg("behavioural_weight"),
        "diversity_strength": _parse_float_arg("diversity_strength"),
        "novelty_strength": _parse_float_arg("novelty_strength"),
        "content_weight": _parse_float_arg("content_weight"),
        "collaborative_weight": _parse_float_arg("collaborative_weight"),
        "page": _parse_int_arg("page", default=1) or 1,
        "limit": _parse_int_arg("limit", default=20) or 20,
    }


@recommendation_bp.get("/recommendations")
@require_auth
@_recommendation_rate_limit()
def get_my_recommendations():
    """Return personalized content-based recommendations for the authenticated user."""
    kwargs = _extract_recommendation_kwargs()
    kwargs.pop("content_weight", None)
    kwargs.pop("collaborative_weight", None)
    result = recommendation_service.get_recommendations(g.current_user_id, **kwargs)
    return success_response(data={"recommendations": result})


@recommendation_bp.get("/recommendations/rewatch")
@require_auth
@_recommendation_rate_limit()
def get_my_rewatch_recommendations():
    """Return content-based rewatch recommendations from watched titles."""
    kwargs = _extract_recommendation_kwargs(force_rewatch=True)
    kwargs.pop("content_weight", None)
    kwargs.pop("collaborative_weight", None)
    result = recommendation_service.get_recommendations(g.current_user_id, **kwargs)
    return success_response(data={"recommendations": result})


@recommendation_bp.get("/recommendations/collaborative")
@require_auth
@_recommendation_rate_limit()
def get_my_collaborative_recommendations():
    """Return collaborative filtering recommendations based on similar users and items."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"media_type", "include_watched", "page", "limit"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    result = collaborative_service.get_collaborative_recommendations(
        g.current_user_id,
        media_type=request.args.get("media_type", "all"),
        include_watched=_parse_bool_arg("include_watched", default=False),
        page=_parse_int_arg("page", default=1) or 1,
        limit=_parse_int_arg("limit", default=20) or 20,
    )
    return success_response(data={"recommendations": result})


@recommendation_bp.get("/recommendations/hybrid")
@require_auth
@_recommendation_rate_limit()
def get_my_hybrid_recommendations():
    """Return hybrid recommendations blending content relevance and collaborative signals."""
    kwargs = _extract_recommendation_kwargs()
    result = recommendation_service.get_hybrid_recommendations(g.current_user_id, **kwargs)
    return success_response(data={"recommendations": result})


@recommendation_bp.get("/users/<user_id>/recommendations")
@require_auth
@_recommendation_rate_limit()
def get_user_recommendations(user_id: str):
    """Return personalized recommendations for a specific user (owner only)."""
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    kwargs = _extract_recommendation_kwargs()
    kwargs.pop("content_weight", None)
    kwargs.pop("collaborative_weight", None)
    result = recommendation_service.get_recommendations(oid, **kwargs)
    return success_response(data={"recommendations": result})


@recommendation_bp.get("/users/<target_user_id>/compatibility")
@require_auth
@_recommendation_rate_limit()
def get_user_compatibility(target_user_id: str):
    """Compare the authenticated user's cinematic taste with another user (privacy-checked)."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    if raw_args:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in sorted(raw_args.keys())},
        )
    validate_object_id(target_user_id, "target_user_id")
    comparison = compatibility_service.compare_user_tastes(g.current_user_id, target_user_id)
    return success_response(data={"compatibility": comparison})


@recommendation_bp.get("/recommendations/homepage")
@require_auth
@_recommendation_rate_limit()
def get_my_homepage_recommendations():
    """Return personalised homepage recommendation sections without duplicate titles."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"media_type", "section_limit"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    result = homepage_service.get_personalised_homepage(
        g.current_user_id,
        media_type=request.args.get("media_type", "all"),
        section_limit=_parse_int_arg("section_limit", default=8) or 8,
    )
    return success_response(data={"homepage": result})


@recommendation_bp.get("/recommendations/sections/<section_key>")
@require_auth
@_recommendation_rate_limit()
def get_my_recommendation_section(section_key: str):
    """Return a single personalised recommendation section with pagination."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"media_type", "page", "limit"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    section = homepage_service.get_single_section(
        g.current_user_id,
        section_key,
        media_type=request.args.get("media_type", "all"),
        page=_parse_int_arg("page", default=1) or 1,
        limit=_parse_int_arg("limit", default=12) or 12,
    )
    return success_response(data={"section": section})


@recommendation_bp.get("/recommendations/hidden-gems")
@require_auth
@_recommendation_rate_limit()
def get_my_hidden_gems():
    """Return lesser-known, high-quality Hidden Gems tailored to the user's taste."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"media_type", "page", "limit"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    gems = hidden_gems_service.get_hidden_gems(
        g.current_user_id,
        media_type=request.args.get("media_type", "all"),
        page=_parse_int_arg("page", default=1) or 1,
        limit=_parse_int_arg("limit", default=12) or 12,
    )
    return success_response(data={"hidden_gems": gems})


@recommendation_bp.get("/recommendations/explain/<int:tmdb_id>")
@require_auth
@_recommendation_rate_limit()
def get_my_recommendation_explanation(tmdb_id: int):
    """Return a factual, evidence-grounded explanation for a recommended title."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    allowed = {"media_type"}
    unexpected = sorted(set(raw_args.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    explanation = recommendation_service.get_recommendation_explanation(
        g.current_user_id,
        tmdb_id,
        media_type=request.args.get("media_type", "movie"),
    )
    return success_response(data={"explanation": explanation})
