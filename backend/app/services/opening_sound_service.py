"""Admin-managed application opening sound configuration & safe audio validation (Stage 5)."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from app.extensions import mongo
from app.models import SYSTEM_SETTINGS_COLLECTION
from app.utils.errors import ValidationError

MAX_OPENING_SOUND_BYTES = 256 * 1024  # 256 KB limit for lightweight MongoDB persistence

SUPPORTED_SOUND_PRESETS: tuple[dict[str, str], ...] = (
    {"id": "cinematic_chime", "label": "Cinematic Chime"},
    {"id": "theater_curtain", "label": "Theater Curtain"},
    {"id": "projector_click", "label": "Projector Click"},
    {"id": "soft_chord", "label": "Soft Teal Chord"},
)
VALID_PRESET_IDS: frozenset[str] = frozenset({p["id"] for p in SUPPORTED_SOUND_PRESETS} | {"custom"})

ALLOWED_AUDIO_EXTENSIONS: dict[str, str] = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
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


def validate_and_encode_audio_upload(filename: str, raw_bytes: bytes) -> dict[str, str]:
    """Validate audio extension, size, and magic bytes; return safe base64 data URI."""
    safe_name = Path(str(filename or "")).name
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise ValidationError(message="Unsupported audio format. Allowed: .mp3, .wav, .ogg.")
    if not raw_bytes:
        raise ValidationError(message="Uploaded audio file is empty.")
    if len(raw_bytes) > MAX_OPENING_SOUND_BYTES:
        raise ValidationError(message="Audio file exceeds the 256 KB size limit.")
    if not _is_valid_audio_magic(raw_bytes, ext):
        raise ValidationError(message="Invalid or unsafe audio file content.")

    mime = ALLOWED_AUDIO_EXTENSIONS[ext]
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return {
        "custom_name": safe_name[:80],
        "custom_audio_url": f"data:{mime};base64,{b64}",
    }


def serialize_opening_sound(doc: dict[str, Any] | None) -> dict[str, Any]:
    raw = doc or {}
    preset = str(raw.get("opening_sound_preset") or "cinematic_chime")
    if preset not in VALID_PRESET_IDS:
        preset = "cinematic_chime"
    custom_url = raw.get("opening_sound_custom_data")
    return {
        "enabled": bool(raw.get("opening_sound_enabled", False)),
        "preset": preset,
        "custom_audio_url": custom_url if isinstance(custom_url, str) and custom_url.startswith("data:audio/") else None,
        "custom_name": raw.get("opening_sound_custom_name"),
        "supported_presets": list(SUPPORTED_SOUND_PRESETS),
    }


def get_public_opening_sound_config() -> dict[str, Any]:
    db = mongo.get_db()
    doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "global"}) or {}
    return serialize_opening_sound(doc)
