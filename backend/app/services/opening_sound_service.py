"""Admin-managed application opening sound configuration & safe Cloudinary metadata service."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.extensions import mongo
from app.models import SYSTEM_SETTINGS_COLLECTION
from app.utils.errors import ValidationError

MAX_OPENING_SOUND_BYTES = 256 * 1024  # 256 KB server-side upload limit
DEFAULT_OPENING_SOUND_VOLUME = 0.65

SUPPORTED_SOUND_PRESETS: tuple[dict[str, str], ...] = (
    {"id": "cinematic_chime", "label": "Cinematic Chime"},
    {"id": "theater_curtain", "label": "Theater Curtain"},
    {"id": "projector_click", "label": "Projector Click"},
    {"id": "soft_chord", "label": "Soft Teal Chord"},
)
BUILTIN_PRESET_IDS: frozenset[str] = frozenset(p["id"] for p in SUPPORTED_SOUND_PRESETS)
VALID_PRESET_IDS: frozenset[str] = frozenset(BUILTIN_PRESET_IDS | {"custom"})

ALLOWED_AUDIO_EXTENSIONS: dict[str, frozenset[str]] = {
    ".mp3": frozenset({"audio/mpeg", "audio/mp3"}),
    ".wav": frozenset({"audio/wav", "audio/x-wav", "audio/wave"}),
    ".ogg": frozenset({"audio/ogg", "application/ogg"}),
}


def _is_valid_audio_magic(data: bytes, ext: str) -> bool:
    if len(data) < 12:
        return False
    lower_head = data[:64].lstrip().lower()
    if lower_head.startswith((b"<svg", b"<html", b"<!doctype", b"<?xml", b"<?php", b"mz", b"\x7felf", b"#!")):
        return False
    if ext == ".mp3":
        return data.startswith(b"ID3") or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)
    if ext == ".wav":
        return data.startswith(b"RIFF") and data[8:12] == b"WAVE"
    if ext == ".ogg":
        return data.startswith(b"OggS")
    return False


def validate_volume(value: Any) -> float:
    """Validate and clamp opening sound volume in [0.0, 1.0]."""
    if isinstance(value, bool):
        raise ValidationError(message="Volume must be a number between 0 and 1.")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(message="Volume must be a number between 0 and 1.") from exc
    if numeric < 0.0 or numeric > 1.0:
        raise ValidationError(message="Volume must be between 0.0 and 1.0.")
    return round(numeric, 2)


def validate_audio_upload(
    filename: str,
    raw_bytes: bytes,
    *,
    content_type: str | None = None,
) -> dict[str, str]:
    """Validate audio extension, MIME type, size limit, and magic bytes."""
    safe_name = Path(str(filename or "")).name
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise ValidationError(message="Unsupported audio format. Allowed: .mp3, .wav, .ogg.")
    if not raw_bytes:
        raise ValidationError(message="Uploaded audio file is empty.")
    if len(raw_bytes) > MAX_OPENING_SOUND_BYTES:
        raise ValidationError(message="Audio file exceeds the 256 KB size limit.")

    normalized_mime = str(content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime and normalized_mime != "application/octet-stream":
        allowed_mimes = ALLOWED_AUDIO_EXTENSIONS[ext]
        if normalized_mime not in allowed_mimes:
            raise ValidationError(
                message=f"MIME type '{normalized_mime}' does not match {ext} audio."
            )

    if not _is_valid_audio_magic(raw_bytes, ext):
        raise ValidationError(message="Invalid or unsafe audio file content.")

    return {
        "custom_name": safe_name[:80],
        "ext": ext,
    }


def _safe_volume(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return DEFAULT_OPENING_SOUND_VOLUME
    if num < 0.0 or num > 1.0:
        return DEFAULT_OPENING_SOUND_VOLUME
    return round(num, 2)


def serialize_opening_sound(doc: dict[str, Any] | None, *, include_admin_meta: bool = False) -> dict[str, Any]:
    raw = doc or {}
    preset = str(raw.get("opening_sound_preset") or "cinematic_chime")
    if preset not in VALID_PRESET_IDS:
        preset = "cinematic_chime"

    custom_url_raw = raw.get("opening_sound_custom_url")
    custom_url = (
        custom_url_raw.strip()
        if isinstance(custom_url_raw, str) and custom_url_raw.strip().startswith("https://")
        else None
    )

    if preset == "custom" and not custom_url:
        preset = "cinematic_chime"

    payload: dict[str, Any] = {
        "enabled": bool(raw.get("opening_sound_enabled", False)),
        "preset": preset,
        "custom_audio_url": custom_url,
        "custom_name": raw.get("opening_sound_custom_name") if custom_url else None,
        "volume": _safe_volume(raw.get("opening_sound_volume", DEFAULT_OPENING_SOUND_VOLUME)),
        "supported_presets": list(SUPPORTED_SOUND_PRESETS),
    }

    if include_admin_meta:
        payload["cloudinary_public_id"] = (
            str(raw.get("opening_sound_cloudinary_public_id")).strip()
            if custom_url and raw.get("opening_sound_cloudinary_public_id")
            else None
        )
        updated_at = raw.get("updated_at")
        payload["updated_at"] = updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at
        payload["updated_by"] = raw.get("updated_by")

    return payload


def get_public_opening_sound_config() -> dict[str, Any]:
    db = mongo.get_db()
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return serialize_opening_sound(doc, include_admin_meta=False)
