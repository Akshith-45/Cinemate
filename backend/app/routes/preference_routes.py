"""Authenticated user explicit taste preference API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import ensure_ownership, require_auth
from app.models.user_preference_model import PREFERENCE_DIMENSIONS
from app.services import preference_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import check_no_nosql_operators, validate_json_body, validate_object_id

preference_bp = Blueprint("preferences", __name__, url_prefix="/api")

_ALLOWED_PREFERENCE_FIELDS = set(PREFERENCE_DIMENSIONS)


def _preference_rate_limit():
    return rate_limit(
        "preferences_user",
        max_requests_config="PREFERENCE_RATE_LIMIT_MAX",
        window_config="PREFERENCE_RATE_LIMIT_WINDOW_SECONDS",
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


def _parse_optional_float_arg(name: str) -> float | None:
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


@preference_bp.get("/preferences")
@require_auth
@_preference_rate_limit()
def get_my_preferences():
    """Return the authenticated user's explicit taste preferences."""
    _validate_query_params(set())
    prefs = preference_service.get_preferences(g.current_user_id)
    return success_response(data={"preferences": prefs})


@preference_bp.post("/preferences")
@require_auth
@_preference_rate_limit()
def create_my_preferences():
    """Create or replace the authenticated user's explicit taste preferences."""
    _validate_query_params(set())
    payload = validate_json_body(request, allowed_fields=_ALLOWED_PREFERENCE_FIELDS)
    prefs = preference_service.create_or_replace_preferences(g.current_user_id, payload)
    return success_response(
        data={"preferences": prefs},
        message="Preferences saved.",
        status_code=201,
    )


@preference_bp.put("/preferences")
@require_auth
@_preference_rate_limit()
def replace_my_preferences():
    """Replace the authenticated user's explicit taste preferences."""
    _validate_query_params(set())
    payload = validate_json_body(request, allowed_fields=_ALLOWED_PREFERENCE_FIELDS)
    prefs = preference_service.create_or_replace_preferences(g.current_user_id, payload)
    return success_response(
        data={"preferences": prefs},
        message="Preferences updated.",
    )


@preference_bp.patch("/preferences")
@require_auth
@_preference_rate_limit()
def update_my_preferences():
    """Partially update selected dimensions of the authenticated user's preferences."""
    _validate_query_params(set())
    payload = validate_json_body(request, allowed_fields=_ALLOWED_PREFERENCE_FIELDS)
    prefs = preference_service.update_preferences(g.current_user_id, payload)
    return success_response(
        data={"preferences": prefs},
        message="Preferences updated.",
    )


@preference_bp.post("/preferences/reset")
@require_auth
@_preference_rate_limit()
def reset_my_preferences():
    """Reset all explicit taste preference dimensions to empty."""
    _validate_query_params(set())
    prefs = preference_service.reset_preferences(g.current_user_id)
    return success_response(
        data={"preferences": prefs},
        message="Preferences reset.",
    )


@preference_bp.delete("/preferences")
@require_auth
@_preference_rate_limit()
def delete_my_preferences():
    """Delete the authenticated user's explicit taste preference record."""
    _validate_query_params(set())
    result = preference_service.delete_preferences(g.current_user_id)
    return success_response(
        data=result,
        message="Preferences deleted.",
    )


@preference_bp.get("/preferences/combined")
@require_auth
@_preference_rate_limit()
def get_my_combined_preferences():
    """Return the combined explicit + behavioural taste vector ready for Step 3.3."""
    _validate_query_params({"explicit_weight", "behavioural_weight"})
    explicit_weight = _parse_optional_float_arg("explicit_weight")
    behavioural_weight = _parse_optional_float_arg("behavioural_weight")
    combined = preference_service.get_combined_taste_vector(
        g.current_user_id,
        explicit_weight=explicit_weight,
        behavioural_weight=behavioural_weight,
    )
    return success_response(data={"combined_profile": combined})


@preference_bp.get("/users/<user_id>/preferences")
@require_auth
@_preference_rate_limit()
def get_user_preferences_route(user_id: str):
    """Retrieve explicit preferences for a specific user (owner only)."""
    _validate_query_params(set())
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    prefs = preference_service.get_preferences(oid)
    return success_response(data={"preferences": prefs})


@preference_bp.put("/users/<user_id>/preferences")
@require_auth
@_preference_rate_limit()
def replace_user_preferences_route(user_id: str):
    """Replace explicit preferences for a specific user (owner only)."""
    _validate_query_params(set())
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    payload = validate_json_body(request, allowed_fields=_ALLOWED_PREFERENCE_FIELDS)
    prefs = preference_service.create_or_replace_preferences(oid, payload)
    return success_response(
        data={"preferences": prefs},
        message="Preferences updated.",
    )


@preference_bp.patch("/users/<user_id>/preferences")
@require_auth
@_preference_rate_limit()
def update_user_preferences_route(user_id: str):
    """Partially update explicit preferences for a specific user (owner only)."""
    _validate_query_params(set())
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    payload = validate_json_body(request, allowed_fields=_ALLOWED_PREFERENCE_FIELDS)
    prefs = preference_service.update_preferences(oid, payload)
    return success_response(
        data={"preferences": prefs},
        message="Preferences updated.",
    )


@preference_bp.delete("/users/<user_id>/preferences")
@require_auth
@_preference_rate_limit()
def delete_user_preferences_route(user_id: str):
    """Delete explicit preferences for a specific user (owner only)."""
    _validate_query_params(set())
    oid = validate_object_id(user_id, "user_id")
    ensure_ownership(user_id, allow_admin=False)
    result = preference_service.delete_preferences(oid)
    return success_response(
        data=result,
        message="Preferences deleted.",
    )
