"""Movie/TV review CRUD and review like API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth, require_auth
from app.services import review_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import parse_optional_int, validate_json_body, validate_query_params

review_bp = Blueprint("reviews", __name__)


def _reviews_rate_limit():
    return rate_limit(
        "reviews_api",
        max_requests_config="REVIEWS_RATE_LIMIT_MAX",
        window_config="REVIEWS_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


def _validate_query_params(allowed_keys: set[str]) -> None:
    validate_query_params(dict(request.args), allowed_keys)


_parse_optional_int = parse_optional_int


@review_bp.get("/api/verdicts")
@optional_auth
@_reviews_rate_limit()
def list_verdicts_route():
    """GET /api/verdicts - Retrieve active backend-configured review verdicts."""
    _validate_query_params(set())
    verdicts = review_service.list_active_verdicts()
    return success_response(data={"verdicts": verdicts}, message="Verdicts retrieved.")


@review_bp.get("/api/users/<user_id>/reviews")
@optional_auth
@_reviews_rate_limit()
def list_user_reviews_route(user_id: str):
    """GET /api/users/<user_id>/reviews - List a user's visible reviews with filtering & pagination."""
    _validate_query_params({"media_type", "search", "page", "limit", "skip"})
    filters: dict[str, object] = {}
    for key in ("page", "limit", "skip"):
        parsed = _parse_optional_int(request.args.get(key), key)
        if parsed is not None:
            filters[key] = parsed
    if request.args.get("media_type") is not None and request.args.get("media_type", "").strip():
        filters["media_type"] = request.args.get("media_type", "").strip()
    if request.args.get("search") is not None and request.args.get("search", "").strip():
        filters["search"] = request.args.get("search", "").strip()

    result = review_service.list_user_reviews(
        user_id,
        filters or None,
        viewer_user_id=getattr(g, "current_user_id", None),
    )
    return success_response(data=result, message="User reviews retrieved.")


@review_bp.get("/api/movies/<tmdb_id>/reviews")
@optional_auth
@_reviews_rate_limit()
def list_media_reviews_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/reviews - List visible reviews with pagination."""
    _validate_query_params({"media_type", "page", "limit", "skip"})
    media_type = request.args.get("media_type") or "movie"
    filters: dict[str, object] = {}
    for key in ("page", "limit", "skip"):
        parsed = _parse_optional_int(request.args.get(key), key)
        if parsed is not None:
            filters[key] = parsed

    result = review_service.list_media_reviews(
        tmdb_id,
        media_type,
        filters or None,
        viewer_user_id=getattr(g, "current_user_id", None),
    )
    return success_response(data=result, message="Reviews retrieved.")


@review_bp.get("/api/movies/<tmdb_id>/verdict-summary")
@optional_auth
@_reviews_rate_limit()
def get_media_verdict_summary_route(tmdb_id: str):
    """GET /api/movies/<tmdb_id>/verdict-summary - Aggregated Community Verdict counts & percentages."""
    _validate_query_params({"media_type"})
    media_type = request.args.get("media_type") or "movie"
    summary = review_service.get_media_verdict_summary(
        tmdb_id,
        media_type,
        viewer_user_id=getattr(g, "current_user_id", None),
    )
    return success_response(data={"verdict_summary": summary}, message="Community verdict retrieved.")


@review_bp.put("/api/movies/<tmdb_id>/verdict")
@require_auth
@_reviews_rate_limit()
def set_media_verdict_route(tmdb_id: str):
    """PUT /api/movies/<tmdb_id>/verdict - Submit or change the user's Community Verdict vote."""
    _validate_query_params({"media_type"})
    payload = validate_json_body(
        request,
        required_fields={"verdict_id"},
        allowed_fields={"verdict_id", "media_type"},
    )
    media_type = payload.get("media_type") or request.args.get("media_type") or "movie"
    summary = review_service.set_media_verdict(
        g.current_user_id,
        tmdb_id,
        media_type,
        payload["verdict_id"],
    )
    return success_response(data={"verdict_summary": summary}, message="Verdict saved.")


@review_bp.delete("/api/movies/<tmdb_id>/verdict")
@require_auth
@_reviews_rate_limit()
def clear_media_verdict_route(tmdb_id: str):
    """DELETE /api/movies/<tmdb_id>/verdict - Remove the user's Community Verdict vote."""
    _validate_query_params({"media_type"})
    media_type = request.args.get("media_type") or "movie"
    if request.data and request.data.strip():
        payload = validate_json_body(request, allowed_fields={"media_type"})
        media_type = payload.get("media_type") or media_type
    summary = review_service.clear_media_verdict(
        g.current_user_id,
        tmdb_id,
        media_type,
    )
    return success_response(data={"verdict_summary": summary}, message="Verdict removed.")


@review_bp.post("/api/movies/<tmdb_id>/reviews")
@require_auth
@_reviews_rate_limit()
def create_review_route(tmdb_id: str):
    """POST /api/movies/<tmdb_id>/reviews - Create one active review for a movie or TV item."""
    _validate_query_params({"media_type"})
    payload = validate_json_body(
        request,
        required_fields={"body"},
        allowed_fields={"title", "body", "contains_spoilers", "media_type", "verdict_id"},
    )
    media_type = payload.pop("media_type", None) or request.args.get("media_type") or "movie"
    created = review_service.create_review(g.current_user_id, tmdb_id, media_type, payload)
    return success_response(
        data={"review": created},
        message="Review created successfully.",
        status_code=201,
    )


@review_bp.get("/api/reviews/<review_id>")
@optional_auth
@_reviews_rate_limit()
def get_review_route(review_id: str):
    """GET /api/reviews/<review_id> - Retrieve a single review respecting author privacy."""
    _validate_query_params(set())
    review = review_service.get_review(getattr(g, "current_user_id", None), review_id)
    return success_response(data={"review": review}, message="Review retrieved.")


@review_bp.put("/api/reviews/<review_id>")
@require_auth
@_reviews_rate_limit()
def update_review_route(review_id: str):
    """PUT /api/reviews/<review_id> - Update authenticated author's active review."""
    _validate_query_params(set())
    payload = validate_json_body(
        request,
        allowed_fields={"title", "body", "contains_spoilers", "verdict_id"},
    )
    updated = review_service.update_review(g.current_user_id, review_id, payload)
    return success_response(data={"review": updated}, message="Review updated successfully.")


@review_bp.delete("/api/reviews/<review_id>")
@require_auth
@_reviews_rate_limit()
def delete_review_route(review_id: str):
    """DELETE /api/reviews/<review_id> - Soft-delete authenticated author's active review."""
    _validate_query_params(set())
    removed = review_service.delete_review(g.current_user_id, review_id)
    return success_response(data={"review": removed}, message="Review deleted successfully.")


@review_bp.post("/api/reviews/<review_id>/like")
@require_auth
@_reviews_rate_limit()
def like_review_route(review_id: str):
    """POST /api/reviews/<review_id>/like - Idempotently like an accessible active review."""
    _validate_query_params(set())
    if request.data and request.data.strip():
        validate_json_body(request, allowed_fields=set())
    result = review_service.like_review(g.current_user_id, review_id)
    return success_response(data=result, message="Review liked.")


@review_bp.delete("/api/reviews/<review_id>/like")
@require_auth
@_reviews_rate_limit()
def unlike_review_route(review_id: str):
    """DELETE /api/reviews/<review_id>/like - Idempotently unlike an accessible active review."""
    _validate_query_params(set())
    if request.data and request.data.strip():
        validate_json_body(request, allowed_fields=set())
    result = review_service.unlike_review(g.current_user_id, review_id)
    return success_response(data=result, message="Review like removed.")
