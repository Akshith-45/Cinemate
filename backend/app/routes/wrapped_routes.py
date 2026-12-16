"""Authenticated CineMate Wrapped analytics routes (Phase 5.1)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth
from app.services import wrapped_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators

wrapped_bp = Blueprint("wrapped", __name__, url_prefix="/api")

_ALLOWED_QUERY_PARAMS = frozenset(
    {"period", "year", "month", "start_date", "end_date", "refresh"}
)


@wrapped_bp.get("/wrapped")
@require_auth
@rate_limit("wrapped_user", default_max=30, default_window=60)
def get_my_wrapped():
    """GET /api/wrapped - Return the authenticated user's CineMate Wrapped recap."""
    raw_args = dict(request.args)
    check_no_nosql_operators(raw_args, path="query")
    unexpected = sorted(set(raw_args.keys()) - _ALLOWED_QUERY_PARAMS)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )
    force_refresh = str(request.args.get("refresh", "")).strip().lower() in {"1", "true", "yes"}
    data = wrapped_service.build_user_wrapped(
        g.current_user_id,
        period=request.args.get("period", "year"),
        year=request.args.get("year"),
        month=request.args.get("month"),
        start_date=request.args.get("start_date"),
        end_date=request.args.get("end_date"),
        force_refresh=force_refresh,
    )
    return success_response(
        data={"wrapped": data},
        message="CineMate Wrapped generated.",
        status_code=200,
    )
