"""Service layer for persistent user recommendation feedback."""

from __future__ import annotations

from typing import Any

from app.models.recommendation_feedback_model import (
    delete_recommendation_feedback,
    list_recommendation_feedback,
    upsert_recommendation_feedback,
    validate_feedback_type,
)
from app.utils.errors import ValidationError
from app.utils.validators import validate_media_type, validate_object_id, validate_tmdb_id

_MAX_REASON_LENGTH = 200


def _coerce_user_id(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _clean_reason(reason: Any) -> str:
    if reason is None:
        return ""
    if not isinstance(reason, str):
        raise ValidationError(
            message="Validation failed",
            errors={"reason": "Reason must be a string."},
        )
    cleaned = " ".join(reason.strip().split())
    if len(cleaned) > _MAX_REASON_LENGTH:
        raise ValidationError(
            message="Validation failed",
            errors={"reason": f"Reason must not exceed {_MAX_REASON_LENGTH} characters."},
        )
    return cleaned


def submit_feedback(
    user_id: Any,
    *,
    tmdb_id: Any,
    media_type: Any = "movie",
    feedback_type: Any,
    reason: Any = None,
) -> dict[str, Any]:
    """Create or update persistent feedback for a recommended title."""
    uid = _coerce_user_id(user_id)
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    ftype = validate_feedback_type(feedback_type, "feedback_type")
    cleaned_reason = _clean_reason(reason)

    result = upsert_recommendation_feedback(
        uid,
        tid,
        mtype,
        ftype,
        reason=cleaned_reason,
    )
    try:
        from app.services import wrapped_service

        wrapped_service.invalidate_user_wrapped_cache(uid)
    except Exception:
        pass
    return result


def remove_feedback(
    user_id: Any,
    *,
    tmdb_id: Any,
    media_type: Any = "movie",
) -> dict[str, Any]:
    """Remove/reverse user feedback for a specific title."""
    uid = _coerce_user_id(user_id)
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    deleted = delete_recommendation_feedback(uid, tid, mtype)
    try:
        from app.services import wrapped_service

        wrapped_service.invalidate_user_wrapped_cache(uid)
    except Exception:
        pass
    return {
        "deleted": deleted,
        "tmdb_id": tid,
        "media_type": mtype,
    }


def list_user_feedback(
    user_id: Any,
    *,
    feedback_type: Any = None,
    media_type: Any = None,
    limit: int = 100,
    skip: int = 0,
) -> list[dict[str, Any]]:
    """List feedback entries for the authenticated user."""
    uid = _coerce_user_id(user_id)
    return list_recommendation_feedback(
        uid,
        feedback_type=feedback_type,
        media_type=media_type,
        limit=limit,
        skip=skip,
    )


def get_feedback_map(
    user_id: Any,
    *,
    media_type: str | None = None,
) -> dict[tuple[str, int], dict[str, Any]]:
    """Return a fast {(media_type, tmdb_id): feedback_doc} lookup map for ranking."""
    uid = _coerce_user_id(user_id)
    records = list_recommendation_feedback(
        uid,
        media_type=media_type if media_type in {"movie", "tv"} else None,
        limit=200,
        skip=0,
    )
    return {(rec["media_type"], int(rec["tmdb_id"])): rec for rec in records}
