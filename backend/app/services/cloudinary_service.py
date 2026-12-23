"""Cloudinary image upload and deletion service for user profile pictures."""

from __future__ import annotations

import io
import logging
from typing import Any

import cloudinary
import cloudinary.uploader
from flask import current_app

from app.utils.errors import AppError, ConfigurationError

logger = logging.getLogger(__name__)


def _configure_cloudinary() -> None:
    cloud_name = str(current_app.config.get("CLOUDINARY_CLOUD_NAME", "")).strip()
    api_key = str(current_app.config.get("CLOUDINARY_API_KEY", "")).strip()
    api_secret = str(current_app.config.get("CLOUDINARY_API_SECRET", "")).strip()

    if not cloud_name or not api_key or not api_secret:
        raise ConfigurationError(
            message=(
                "Cloudinary is not configured. Set CLOUDINARY_CLOUD_NAME, "
                "CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET."
            )
        )

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


def upload_profile_image(image_bytes: bytes, *, user_id: str) -> dict[str, str]:
    """Upload validated image bytes to Cloudinary and return secure_url and public_id."""
    _configure_cloudinary()

    try:
        result: dict[str, Any] = cloudinary.uploader.upload(
            io.BytesIO(image_bytes),
            folder="cinemate/profile_pictures",
            public_id=f"user_{user_id}",
            overwrite=True,
            invalidate=True,
            resource_type="image",
            allowed_formats=["jpg", "jpeg", "png", "webp"],
        )
    except Exception as exc:
        logger.error(
            "Cloudinary upload failed",
            extra={"user_id": user_id, "error_type": type(exc).__name__},
        )
        raise AppError(
            message="Failed to upload profile image. Please try again later.",
            status_code=502,
            code="UPLOAD_FAILED",
        ) from exc

    secure_url = str(result.get("secure_url") or result.get("url") or "").strip()
    public_id = str(result.get("public_id") or "").strip()
    if not secure_url or not public_id:
        raise AppError(
            message="Image storage provider returned an incomplete response.",
            status_code=502,
            code="UPLOAD_FAILED",
        )

    return {"secure_url": secure_url, "public_id": public_id}


def delete_profile_image(public_id: str | None) -> None:
    """Remove a previously uploaded Cloudinary profile picture if present."""
    if not public_id:
        return

    _configure_cloudinary()
    try:
        cloudinary.uploader.destroy(public_id, resource_type="image", invalidate=True)
    except Exception as exc:
        logger.warning(
            "Failed to delete Cloudinary profile asset",
            extra={"error_type": type(exc).__name__},
        )


def upload_opening_sound_audio(audio_bytes: bytes, *, filename: str = "opening_sound") -> dict[str, str]:
    """Upload validated opening sound audio bytes to Cloudinary and return secure_url and public_id."""
    _configure_cloudinary()

    try:
        result: dict[str, Any] = cloudinary.uploader.upload(
            io.BytesIO(audio_bytes),
            folder="raid/opening-sounds",
            resource_type="video",
            allowed_formats=["mp3", "wav", "ogg"],
            use_filename=True,
            unique_filename=True,
            overwrite=False,
            invalidate=True,
        )
    except Exception as exc:
        logger.error(
            "Cloudinary opening sound upload failed",
            extra={"error_type": type(exc).__name__, "sound_filename": filename[:80]},
        )
        raise AppError(
            message="Failed to upload opening sound to cloud storage. Please try again later.",
            status_code=502,
            code="UPLOAD_FAILED",
        ) from exc

    secure_url = str(result.get("secure_url") or result.get("url") or "").strip()
    public_id = str(result.get("public_id") or "").strip()
    if not secure_url or not public_id:
        raise AppError(
            message="Audio storage provider returned an incomplete response.",
            status_code=502,
            code="UPLOAD_FAILED",
        )

    return {"secure_url": secure_url, "public_id": public_id}


def delete_opening_sound_audio(public_id: str | None) -> bool:
    """Remove a previously uploaded Cloudinary opening sound asset if present."""
    if not public_id:
        return True

    _configure_cloudinary()
    try:
        cloudinary.uploader.destroy(public_id, resource_type="video", invalidate=True)
        return True
    except Exception as exc:
        logger.warning(
            "Failed to delete Cloudinary opening sound asset",
            extra={"error_type": type(exc).__name__},
        )
        return False
