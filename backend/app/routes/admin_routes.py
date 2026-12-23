"""Administrator-only system configuration routes."""

from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, g, request

from app.extensions import mongo
from app.middleware import require_auth, require_roles
from app.models import (
    SYSTEM_SETTINGS_COLLECTION,
    create_content_report,
    list_admin_audit_logs,
    list_content_reports,
    record_admin_audit,
    utc_now,
)
from app.services import admin_service, ai_provider_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body, validate_number_range, validate_pagination_page

from app.services.cloudinary_service import (
    delete_opening_sound_audio,
    upload_opening_sound_audio,
)
from app.services.opening_sound_service import (
    BUILTIN_PRESET_IDS,
    DEFAULT_OPENING_SOUND_VOLUME,
    VALID_PRESET_IDS,
    serialize_opening_sound,
    validate_audio_upload,
    validate_volume,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")
reports_bp = Blueprint("reports", __name__, url_prefix="/api/reports")

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_SETTINGS: dict[str, Any] = {
    "registration_enabled": True,
    "maintenance_mode": False,
    "opening_sound_enabled": False,
    "opening_sound_preset": "cinematic_chime",
    "opening_sound_volume": DEFAULT_OPENING_SOUND_VOLUME,
}


def _serialize_admin_settings(doc: dict[str, Any]) -> dict[str, Any]:
    sound = serialize_opening_sound(doc, include_admin_meta=True)
    return {
        "registration_enabled": bool(
            doc.get("registration_enabled", DEFAULT_SYSTEM_SETTINGS["registration_enabled"])
        ),
        "maintenance_mode": bool(
            doc.get("maintenance_mode", DEFAULT_SYSTEM_SETTINGS["maintenance_mode"])
        ),
        "opening_sound_enabled": sound["enabled"],
        "opening_sound_preset": sound["preset"],
        "opening_sound_custom_url": sound["custom_audio_url"],
        "opening_sound_custom_name": sound["custom_name"],
        "opening_sound_cloudinary_public_id": sound["cloudinary_public_id"],
        "opening_sound_volume": sound["volume"],
        "opening_sound_updated_at": sound["updated_at"],
        "opening_sound_updated_by": sound["updated_by"],
        "supported_sound_presets": sound["supported_presets"],
    }


@admin_bp.get("/settings")
@require_auth
@require_roles("admin")
def get_system_settings():
    """GET /api/admin/settings - Retrieve non-secret system-wide settings (admin only)."""
    db = mongo.get_db()
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return success_response(
        data={"settings": _serialize_admin_settings(doc)},
        message="System settings retrieved.",
        status_code=200,
    )


@admin_bp.patch("/settings")
@require_auth
@require_roles("admin")
def update_system_settings():
    """PATCH /api/admin/settings - Update system-wide configuration (admin only)."""
    payload = validate_json_body(
        request,
        allowed_fields={
            "registration_enabled",
            "maintenance_mode",
            "opening_sound_enabled",
            "opening_sound_preset",
            "opening_sound_volume",
        },
    )
    if not payload:
        raise ValidationError(
            message="Validation failed",
            errors={"settings": "Provide at least one setting to update."},
        )

    errors: dict[str, str] = {}
    updates: dict[str, Any] = {}
    for field in ("registration_enabled", "maintenance_mode", "opening_sound_enabled"):
        if field in payload:
            if not isinstance(payload[field], bool):
                errors[field] = f"{field} must be a boolean."
            else:
                updates[field] = payload[field]

    if "opening_sound_preset" in payload:
        preset = str(payload["opening_sound_preset"] or "").strip()
        if preset not in VALID_PRESET_IDS:
            errors["opening_sound_preset"] = "Unsupported opening sound preset."
        else:
            updates["opening_sound_preset"] = preset

    if "opening_sound_volume" in payload:
        updates["opening_sound_volume"] = validate_volume(payload["opening_sound_volume"])

    if errors:
        raise ValidationError(message="Validation failed", errors=errors)

    updates["updated_at"] = utc_now()
    updates["updated_by"] = g.current_user_id

    db = mongo.get_db()
    if updates.get("opening_sound_preset") == "custom":
        existing_doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
        if not existing_doc.get("opening_sound_custom_url"):
            raise ValidationError(message="Upload a custom audio clip before selecting 'custom'.")

    db[SYSTEM_SETTINGS_COLLECTION].update_one(
        {"_id": "global"},
        {"$set": updates},
        upsert=True,
    )
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}

    logger.info(
        "Security event: administrator updated system settings",
        extra={"admin_user_id": g.current_user_id},
    )

    return success_response(
        data={"settings": _serialize_admin_settings(doc)},
        message="System settings updated.",
        status_code=200,
    )


@admin_bp.post("/settings/opening-sound/upload")
@require_auth
@require_roles("admin")
def upload_opening_sound():
    """POST /api/admin/settings/opening-sound/upload - Validate, upload to Cloudinary, and store metadata."""
    file_obj = request.files.get("file")
    if file_obj is None:
        raise ValidationError(message="Audio file is required.")

    raw_bytes = file_obj.read()
    meta = validate_audio_upload(
        file_obj.filename or "",
        raw_bytes,
        content_type=getattr(file_obj, "mimetype", None) or getattr(file_obj, "content_type", None),
    )

    db = mongo.get_db()
    existing_doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    old_public_id = existing_doc.get("opening_sound_cloudinary_public_id")

    uploaded = upload_opening_sound_audio(raw_bytes, filename=meta["custom_name"])
    now = utc_now()
    db[SYSTEM_SETTINGS_COLLECTION].update_one(
        {"_id": "global"},
        {
            "$set": {
                "opening_sound_preset": "custom",
                "opening_sound_custom_url": uploaded["secure_url"],
                "opening_sound_cloudinary_public_id": uploaded["public_id"],
                "opening_sound_custom_name": meta["custom_name"],
                "updated_at": now,
                "updated_by": g.current_user_id,
            },
            "$unset": {
                "opening_sound_custom_data": "",
            },
        },
        upsert=True,
    )

    if old_public_id and old_public_id != uploaded["public_id"]:
        delete_opening_sound_audio(old_public_id)

    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return success_response(
        data={"settings": _serialize_admin_settings(doc)},
        message="Opening sound uploaded.",
        status_code=200,
    )


@admin_bp.delete("/settings/opening-sound/custom")
@require_auth
@require_roles("admin")
def delete_custom_opening_sound():
    """DELETE /api/admin/settings/opening-sound/custom - Remove custom Cloudinary audio and restore preset."""
    restore_preset = str(request.args.get("preset") or "cinematic_chime").strip()
    if restore_preset not in BUILTIN_PRESET_IDS:
        restore_preset = "cinematic_chime"

    db = mongo.get_db()
    existing_doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    old_public_id = existing_doc.get("opening_sound_cloudinary_public_id")

    now = utc_now()
    next_preset = (
        restore_preset
        if existing_doc.get("opening_sound_preset") in (None, "", "custom")
        else existing_doc.get("opening_sound_preset")
    )
    if next_preset not in BUILTIN_PRESET_IDS:
        next_preset = "cinematic_chime"

    db[SYSTEM_SETTINGS_COLLECTION].update_one(
        {"_id": "global"},
        {
            "$set": {
                "opening_sound_preset": next_preset,
                "updated_at": now,
                "updated_by": g.current_user_id,
            },
            "$unset": {
                "opening_sound_custom_url": "",
                "opening_sound_cloudinary_public_id": "",
                "opening_sound_custom_name": "",
                "opening_sound_custom_data": "",
            },
        },
        upsert=True,
    )

    if old_public_id:
        delete_opening_sound_audio(old_public_id)

    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return success_response(
        data={"settings": _serialize_admin_settings(doc)},
        message="Custom opening sound removed.",
        status_code=200,
    )


@admin_bp.get("/overview")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def get_admin_overview_route():
    """GET /api/admin/overview - Platform summary metrics for /admin dashboard."""
    overview = admin_service.get_admin_overview()
    return success_response(data={"overview": overview}, message="Admin overview retrieved.")


@admin_bp.get("/users")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_admin_users_route():
    """GET /api/admin/users - Search and inspect user accounts."""
    data = admin_service.list_users_for_admin(
        search=request.args.get("search", ""),
        account_status=request.args.get("status", ""),
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Users retrieved.")


@admin_bp.get("/users/<user_id>")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def get_admin_user_detail_route(user_id: str):
    """GET /api/admin/users/<user_id> - Safe user account details and moderation history."""
    data = admin_service.get_user_detail_for_admin(user_id)
    return success_response(data=data, message="User details retrieved.")


@admin_bp.post("/users/<user_id>/suspend")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def suspend_user_route(user_id: str):
    """POST /api/admin/users/<user_id>/suspend - Suspend a user account with confirmation."""
    payload = validate_json_body(
        request,
        required_fields={"reason", "confirm"},
        allowed_fields={"reason", "confirm"},
    )
    user = admin_service.suspend_user_account(
        admin_user=g.current_user,
        target_user_id=user_id,
        reason=payload.get("reason", ""),
        confirm=payload.get("confirm") is True,
    )
    return success_response(data={"user": user}, message="User account suspended.")


@admin_bp.post("/users/<user_id>/restore")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def restore_user_route(user_id: str):
    """POST /api/admin/users/<user_id>/restore - Restore a suspended user account."""
    payload = validate_json_body(
        request,
        required_fields={"confirm"},
        allowed_fields={"confirm", "reason"},
    )
    user = admin_service.restore_user_account(
        admin_user=g.current_user,
        target_user_id=user_id,
        reason=payload.get("reason", ""),
        confirm=payload.get("confirm") is True,
    )
    return success_response(data={"user": user}, message="User account restored.")


@admin_bp.post("/users/<user_id>/role")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=20, default_window=60)
def update_user_role_route(user_id: str):
    """POST /api/admin/users/<user_id>/role - Update user role (admin only)."""
    payload = validate_json_body(
        request,
        required_fields={"role", "confirm"},
        allowed_fields={"role", "confirm", "reason"},
    )
    user = admin_service.update_user_role(
        admin_user=g.current_user,
        target_user_id=user_id,
        role=payload.get("role", ""),
        confirm=payload.get("confirm") is True,
        reason=payload.get("reason", ""),
    )
    return success_response(data={"user": user}, message="User role updated.")


@admin_bp.get("/catalog/inspect")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def inspect_catalog_route():
    """GET /api/admin/catalog/inspect - Inspect TMDB metadata and local CineMate stats."""
    data = admin_service.inspect_catalog_item(
        tmdb_id=request.args.get("tmdb_id"),
        media_type=request.args.get("media_type", "movie"),
    )
    return success_response(data=data, message="Catalog item inspected.")


@admin_bp.get("/catalog/featured")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def get_featured_catalog_route():
    """GET /api/admin/catalog/featured - Get curated Editor's Picks & Talk of the Town."""
    data = admin_service.get_featured_catalog()
    return success_response(data=data, message="Featured catalog retrieved.")


@admin_bp.put("/catalog/featured")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def update_featured_catalog_route():
    """PUT /api/admin/catalog/featured - Update curated Editor's Picks & Talk of the Town."""
    payload = validate_json_body(
        request,
        allowed_fields={"editor_picks", "talk_of_the_town"},
    )
    data = admin_service.update_featured_catalog(
        admin_user=g.current_user,
        payload=payload,
    )
    return success_response(data=data, message="Featured catalog updated.")


@admin_bp.get("/quizzes")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_admin_quizzes_route():
    """GET /api/admin/quizzes - Inspect quiz rooms and match activity."""
    data = admin_service.list_admin_quizzes(
        status=request.args.get("status", ""),
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(data=data, message="Quiz rooms retrieved.")


@admin_bp.get("/moderation/reports")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_moderation_reports_route():
    """GET /api/admin/moderation/reports - List user-submitted content reports."""
    page = validate_pagination_page(request.args.get("page", 1), max_page=1000)
    raw_limit = request.args.get("limit", 25)
    limit = int(validate_number_range(int(raw_limit) if str(raw_limit).isdigit() else 25, "limit", min_val=1, max_val=50, integer_only=True))
    data = list_content_reports(
        status=request.args.get("status"),
        target_type=request.args.get("target_type"),
        page=page,
        limit=limit,
    )
    return success_response(data=data, message="Content reports retrieved.")


@admin_bp.post("/moderation/reports/<report_id>/resolve")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def resolve_moderation_report_route(report_id: str):
    """POST /api/admin/moderation/reports/<report_id>/resolve - Resolve or dismiss a report."""
    payload = validate_json_body(
        request,
        required_fields={"action"},
        allowed_fields={"action", "reason"},
    )
    report = admin_service.resolve_report_action(
        admin_user=g.current_user,
        report_id=report_id,
        action=payload.get("action", ""),
        reason=payload.get("reason", ""),
    )
    return success_response(data={"report": report}, message="Report moderated.")


@admin_bp.post("/moderation/reviews/<review_id>/remove")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def admin_remove_review_route(review_id: str):
    """POST /api/admin/moderation/reviews/<review_id>/remove - Remove an offending review."""
    payload = validate_json_body(request, required_fields={"reason"}, allowed_fields={"reason"})
    res = admin_service.moderate_review(
        admin_user=g.current_user,
        review_id=review_id,
        reason=payload.get("reason", ""),
    )
    return success_response(data={"review": res}, message="Review removed.")


@admin_bp.post("/moderation/comments/<comment_id>/remove")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=30, default_window=60)
def admin_remove_comment_route(comment_id: str):
    """POST /api/admin/moderation/comments/<comment_id>/remove - Remove an offending comment."""
    payload = validate_json_body(request, required_fields={"reason"}, allowed_fields={"reason"})
    res = admin_service.moderate_comment(
        admin_user=g.current_user,
        comment_id=comment_id,
        reason=payload.get("reason", ""),
    )
    return success_response(data={"comment": res}, message="Comment removed.")


@admin_bp.get("/ai")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def get_admin_ai_status_route():
    """GET /api/admin/ai - Secret-free AI provider health, latency, fallback, and task statistics."""
    overview = admin_service.get_admin_overview()
    return success_response(
        data={
            "ai": overview["ai"],
            "gist": overview["gist"],
            "quizzes": overview["quizzes"],
        },
        message="AI management status retrieved.",
    )


@admin_bp.patch("/ai/config")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=20, default_window=60)
def update_admin_ai_config_route():
    """PATCH /api/admin/ai/config - Update AI primary/fallback provider priority."""
    payload = validate_json_body(
        request,
        required_fields={"primary_provider"},
        allowed_fields={"primary_provider", "fallback_provider"},
    )
    try:
        updated = ai_provider_service.update_provider_priority(
            payload.get("primary_provider", ""),
            payload.get("fallback_provider", "none"),
            admin_id=g.current_user_id,
        )
    except ValueError as exc:
        raise ValidationError(message="Validation failed", errors={"ai_config": str(exc)}) from exc

    record_admin_audit(
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
        action="ai_config_updated",
        target_type="system",
        target_id="ai_config",
        reason="Updated AI provider priority",
        details=updated,
    )
    return success_response(data={"ai_config": updated}, message="AI provider configuration updated.")


@admin_bp.post("/ai/health-check")
@require_auth
@require_roles("admin")
@rate_limit("admin_ai_probe", default_max=10, default_window=60)
def run_admin_ai_health_check_route():
    """POST /api/admin/ai/health-check - Run bounded connectivity check for Gemini & Groq."""
    results = {
        "gemini": ai_provider_service.run_provider_health_check("gemini"),
        "groq": ai_provider_service.run_provider_health_check("groq"),
    }
    return success_response(
        data={"checks": results, "ai": ai_provider_service.get_ai_status_snapshot()},
        message="AI provider health check completed.",
    )


@admin_bp.post("/ai/quiz-batch")
@require_auth
@require_roles("admin")
@rate_limit("admin_ai_batch", default_max=10, default_window=60)
def generate_admin_quiz_batch_route():
    """POST /api/admin/ai/quiz-batch - Controlled question generation batch for a movie."""
    payload = validate_json_body(
        request,
        required_fields={"tmdb_id", "title"},
        allowed_fields={"tmdb_id", "title", "count"},
    )
    res = admin_service.trigger_controlled_quiz_batch(
        admin_user=g.current_user,
        tmdb_id=payload.get("tmdb_id"),
        title=payload.get("title", ""),
        count=payload.get("count", 3),
    )
    return success_response(data=res, message="Controlled quiz question batch completed.")


@admin_bp.get("/audit-logs")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_admin_audit_logs_route():
    """GET /api/admin/audit-logs - Paginated administrative audit logs."""
    page = validate_pagination_page(request.args.get("page", 1), max_page=1000)
    raw_limit = request.args.get("limit", 25)
    limit = int(validate_number_range(int(raw_limit) if str(raw_limit).isdigit() else 25, "limit", min_val=1, max_val=50, integer_only=True))
    data = list_admin_audit_logs(
        action=request.args.get("action"),
        page=page,
        limit=limit,
    )
    return success_response(data=data, message="Audit logs retrieved.")


@admin_bp.get("/jobs")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_background_jobs_route():
    """GET /api/admin/jobs - Inspect recent background jobs."""
    from app.models.background_job_model import list_jobs

    return success_response(data={"items": list_jobs(limit=25)}, message="Background jobs retrieved.")


@admin_bp.post("/jobs/run-maintenance")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=10, default_window=60)
def run_maintenance_jobs_route():
    """POST /api/admin/jobs/run-maintenance - Recover stale jobs and run bounded maintenance."""
    from app.services import job_service

    res = job_service.run_maintenance_jobs()
    record_admin_audit(
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
        action="maintenance_jobs_executed",
        target_type="system",
        target_id="background_jobs",
        reason="Triggered maintenance jobs",
        details={"recovered": res.get("recovered", 0), "processed_count": len(res.get("processed", []))},
    )
    return success_response(data=res, message="Maintenance jobs completed.")


@reports_bp.post("")
@require_auth
@rate_limit("content_reports", default_max=15, default_window=60)
def submit_content_report_route():
    """POST /api/reports - Submit a content report for admin moderation."""
    payload = validate_json_body(
        request,
        required_fields={"target_type", "target_id", "reason"},
        allowed_fields={"target_type", "target_id", "reason", "details"},
    )
    report = create_content_report(
        reporter_id=g.current_user_id,
        target_type=payload.get("target_type", ""),
        target_id=payload.get("target_id", ""),
        reason=payload.get("reason", ""),
        details=payload.get("details", ""),
    )
    return success_response(data={"report": report}, message="Report submitted.", status_code=201)


@admin_bp.get("/integrations")
@require_auth
@require_roles("admin")
@rate_limit("admin_read", default_max=60, default_window=60)
def list_admin_integrations_route():
    """GET /api/admin/integrations - List masked status for external API integrations."""
    from app.services import integration_config_service

    return success_response(
        data={"integrations": integration_config_service.list_admin_integrations()},
        message="Integration configurations retrieved.",
    )


@admin_bp.post("/integrations/<provider>/validate-update")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=15, default_window=60)
def validate_and_update_integration_route(provider: str):
    """POST /api/admin/integrations/<provider>/validate-update - Validate & activate a replacement key."""
    from app.services import integration_config_service

    payload = validate_json_body(
        request,
        required_fields={"api_key"},
        allowed_fields={"api_key"},
    )
    updated = integration_config_service.validate_and_update_integration(
        provider,
        payload.get("api_key", ""),
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
    )
    return success_response(
        data={"integration": updated},
        message=f"{updated['label']} credential validated and activated.",
    )


@admin_bp.post("/integrations/<provider>/test")
@require_auth
@require_roles("admin")
@rate_limit("admin_ai_probe", default_max=20, default_window=60)
def test_admin_integration_route(provider: str):
    """POST /api/admin/integrations/<provider>/test - Test the currently active integration credential."""
    from app.services import integration_config_service

    result = integration_config_service.test_integration_connection(
        provider,
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
    )
    return success_response(
        data={"test": result},
        message=result["message"],
    )


@admin_bp.post("/integrations/<provider>/rollback")
@require_auth
@require_roles("admin")
@rate_limit("admin_write", default_max=10, default_window=60)
def rollback_admin_integration_route(provider: str):
    """POST /api/admin/integrations/<provider>/rollback - Roll back to previous encrypted credential."""
    from app.services import integration_config_service

    updated = integration_config_service.rollback_integration_credential(
        provider,
        admin_id=g.current_user_id,
        admin_username=g.current_user.get("username"),
    )
    return success_response(
        data={"integration": updated},
        message=f"{updated['label']} rolled back to previous credential.",
    )
