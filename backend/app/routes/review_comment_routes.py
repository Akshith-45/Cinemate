"""Review comment, reply, moderation, and comment like API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth, require_auth
from app.services import review_comment_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators, validate_json_body

review_comment_bp = Blueprint("review_comments", __name__)


def _comments_rate_limit():
    return rate_limit(
        "review_comments_api",
        max_requests_config="REVIEWS_RATE_LIMIT_MAX",
        window_config="REVIEWS_RATE_LIMIT_WINDOW_SECONDS",
        default_max=60,
        default_window=60,
    )


def _validate_query_params(allowed_keys: set[str]) -> None:
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    unexpected = sorted(set(raw_args.keys()) - allowed_keys)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )


def _parse_optional_int(raw: str | None, field_name: str) -> int | None:
    if raw is None or not raw.strip():
        return None
    stripped = raw.strip()
    if not stripped.lstrip("+-").isdigit():
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be an integer."},
        )
    return int(stripped)


@review_comment_bp.get("/api/reviews/<review_id>/comments")
@optional_auth
@_comments_rate_limit()
def list_review_comments_route(review_id: str):
    """GET /api/reviews/<review_id>/comments - Paginated top-level comments and replies."""
    _validate_query_params({"page", "limit", "skip"})
    filters: dict[str, object] = {}
    for key in ("page", "limit", "skip"):
        parsed = _parse_optional_int(request.args.get(key), key)
        if parsed is not None:
            filters[key] = parsed

    result = review_comment_service.list_comments(
        review_id,
        filters or None,
        viewer_user_id=getattr(g, "current_user_id", None),
    )
    return success_response(data=result, message="Review comments retrieved.")


@review_comment_bp.post("/api/reviews/<review_id>/comments")
@require_auth
@_comments_rate_limit()
def create_review_comment_route(review_id: str):
    """POST /api/reviews/<review_id>/comments - Add a top-level comment or reply."""
    _validate_query_params(set())
    payload = validate_json_body(
        request,
        required_fields={"body"},
        allowed_fields={"body", "parent_comment_id"},
    )
    created = review_comment_service.create_comment(g.current_user_id, review_id, payload)
    return success_response(
        data={"comment": created},
        message="Comment created successfully.",
        status_code=201,
    )


@review_comment_bp.put("/api/review-comments/<comment_id>")
@require_auth
@_comments_rate_limit()
def update_review_comment_route(comment_id: str):
    """PUT /api/review-comments/<comment_id> - Edit the author's own comment."""
    _validate_query_params(set())
    payload = validate_json_body(
        request,
        required_fields={"body"},
        allowed_fields={"body"},
    )
    updated = review_comment_service.update_comment(g.current_user_id, comment_id, payload)
    return success_response(
        data={"comment": updated},
        message="Comment updated successfully.",
    )


@review_comment_bp.delete("/api/review-comments/<comment_id>")
@require_auth
@_comments_rate_limit()
def delete_review_comment_route(comment_id: str):
    """DELETE /api/review-comments/<comment_id> - Delete comment (author or review owner)."""
    _validate_query_params(set())
    removed = review_comment_service.delete_comment(g.current_user_id, comment_id)
    return success_response(
        data={"comment": removed},
        message="Comment deleted successfully.",
    )


@review_comment_bp.post("/api/review-comments/<comment_id>/like")
@require_auth
@_comments_rate_limit()
def like_review_comment_route(comment_id: str):
    """POST /api/review-comments/<comment_id>/like - Idempotently like an active comment."""
    _validate_query_params(set())
    if request.data and request.data.strip():
        validate_json_body(request, allowed_fields=set())
    result = review_comment_service.like_comment(g.current_user_id, comment_id)
    return success_response(data=result, message="Comment liked.")


@review_comment_bp.delete("/api/review-comments/<comment_id>/like")
@require_auth
@_comments_rate_limit()
def unlike_review_comment_route(comment_id: str):
    """DELETE /api/review-comments/<comment_id>/like - Idempotently unlike a comment."""
    _validate_query_params(set())
    if request.data and request.data.strip():
        validate_json_body(request, allowed_fields=set())
    result = review_comment_service.unlike_comment(g.current_user_id, comment_id)
    return success_response(data=result, message="Comment like removed.")
