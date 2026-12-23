"""Unified message attachment validation and normalization (Stage 1 foundation)."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from app.utils.errors import ValidationError
from app.utils.validators import sanitize_plain_text

MAX_ATTACHMENTS_PER_MESSAGE = 5
SUPPORTED_ATTACHMENT_TYPES: frozenset[str] = frozenset({"movie", "tv", "gif", "link"})

ALLOWED_GIF_HOSTS: frozenset[str] = frozenset(
    {
        "media.giphy.com",
        "i.giphy.com",
        "media0.giphy.com",
        "media1.giphy.com",
        "media2.giphy.com",
        "media3.giphy.com",
        "media4.giphy.com",
    }
)
ALLOWED_GIF_PROVIDERS: frozenset[str] = frozenset({"giphy"})


def _is_unsafe_host(hostname: str) -> bool:
    host = (hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost", "0.0.0.0"} or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        )
    except ValueError:
        return "." not in host


def validate_external_url(raw_url: Any, *, https_only: bool = False) -> str:
    """Validate an external HTTP/HTTPS URL and block unsafe/local destinations."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValidationError(message="Attachment URL is required.")
    candidate = raw_url.strip()
    if len(candidate) > 1024 or any(ch.isspace() for ch in candidate):
        raise ValidationError(message="Invalid attachment URL.")
    parsed = urlparse(candidate)
    allowed_schemes = ("https",) if https_only else ("http", "https")
    if parsed.scheme.lower() not in allowed_schemes:
        raise ValidationError(message="Attachment URL uses an unsupported protocol.")
    if not parsed.hostname or _is_unsafe_host(parsed.hostname):
        raise ValidationError(message="Attachment URL host is not allowed.")
    return candidate


def _validate_poster_path(raw_path: Any) -> str | None:
    if not raw_path:
        return None
    if not isinstance(raw_path, str):
        return None
    cleaned = raw_path.strip()
    if cleaned.startswith("https://image.tmdb.org/t/p/"):
        parts = cleaned.split("/", 6)
        cleaned = f"/{parts[6]}" if len(parts) == 7 and parts[6] else ""
    if not cleaned.startswith("/") or ".." in cleaned or "://" in cleaned or len(cleaned) > 200:
        return None
    return cleaned


def _lookup_cached_media_metadata(tmdb_id: int, media_type: str) -> dict[str, Any]:
    """Best-effort lookup in MongoDB movie_cache to enrich missing poster/year/genres."""
    try:
        from flask import has_app_context
        from app.extensions import mongo

        if not has_app_context():
            return {}
        db = mongo.get_db()
        if db is None:
            return {}
        doc = db["movie_cache"].find_one(
            {"cache_key": f"tmdb:{media_type}:{tmdb_id}"},
            {"response_data": 1},
        )
        data = (doc or {}).get("response_data")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _validate_media_attachment(item: dict[str, Any], media_type: str) -> dict[str, Any]:
    raw_id = item.get("tmdb_id")
    try:
        tmdb_id = int(raw_id)
    except (TypeError, ValueError) as exc:
        raise ValidationError(message="Movie/TV attachment requires a valid tmdb_id.") from exc
    if tmdb_id <= 0:
        raise ValidationError(message="Movie/TV attachment tmdb_id must be positive.")

    title = sanitize_plain_text(str(item.get("title") or ""), collapse_whitespace=True)[:200]
    if not title:
        raise ValidationError(message="Movie/TV attachment requires a title.")

    release_date = sanitize_plain_text(str(item.get("release_date") or ""))[:20]
    release_year = sanitize_plain_text(str(item.get("release_year") or ""))[:10]
    if not release_year and len(release_date) >= 4 and release_date[:4].isdigit():
        release_year = release_date[:4]

    raw_genres = item.get("genres")
    genres: list[str] = []
    if isinstance(raw_genres, list):
        for g in raw_genres[:3]:
            g_str = sanitize_plain_text(str(g or ""), collapse_whitespace=True)[:32]
            if g_str:
                genres.append(g_str)

    poster_path = _validate_poster_path(item.get("poster_path") or item.get("poster_url"))
    if not poster_path or not release_year or not genres:
        cached = _lookup_cached_media_metadata(tmdb_id, media_type)
        if cached:
            if not poster_path:
                poster_path = _validate_poster_path(cached.get("poster_path"))
            if not release_date:
                release_date = sanitize_plain_text(
                    str(cached.get("release_date") or cached.get("first_air_date") or "")
                )[:20]
            if not release_year and len(release_date) >= 4 and release_date[:4].isdigit():
                release_year = release_date[:4]
            if not genres and isinstance(cached.get("genres"), list):
                for g in cached["genres"][:3]:
                    g_name = g.get("name") if isinstance(g, dict) else g
                    g_str = sanitize_plain_text(str(g_name or ""), collapse_whitespace=True)[:32]
                    if g_str:
                        genres.append(g_str)

    return {
        "type": media_type,
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "title": title,
        "poster_path": poster_path,
        "release_date": release_date or None,
        "release_year": release_year or None,
        "genres": genres,
        "detail_path": f"/tv/{tmdb_id}" if media_type == "tv" else f"/movies/{tmdb_id}",
    }


def _validate_gif_attachment(item: dict[str, Any]) -> dict[str, Any]:
    provider = str(item.get("provider") or "").strip().lower()
    if provider not in ALLOWED_GIF_PROVIDERS:
        raise ValidationError(message="Unsupported GIF provider. Only GIPHY is supported.")

    # Validate optional transient URLs if supplied by a client, but never persist GIPHY CDN URLs.
    if item.get("url"):
        url = validate_external_url(item.get("url"), https_only=True)
        host = (urlparse(url).hostname or "").lower()
        if host not in ALLOWED_GIF_HOSTS:
            raise ValidationError(message="GIF URL must come from an approved GIPHY CDN.")

    if item.get("preview_url"):
        preview_url = validate_external_url(item.get("preview_url"), https_only=True)
        preview_host = (urlparse(preview_url).hostname or "").lower()
        if preview_host not in ALLOWED_GIF_HOSTS:
            raise ValidationError(message="GIF preview URL host is not allowed.")

    provider_id = sanitize_plain_text(str(item.get("provider_id") or ""))[:120]
    if not provider_id or not all(ch.isalnum() or ch in "-_" for ch in provider_id):
        raise ValidationError(message="GIF attachment requires a valid GIPHY provider_id.")

    width = item.get("width")
    height = item.get("height")
    safe_w = int(width) if isinstance(width, (int, float)) and 0 < int(width) <= 4096 else None
    safe_h = int(height) if isinstance(height, (int, float)) and 0 < int(height) <= 4096 else None

    return {
        "type": "gif",
        "provider": "giphy",
        "provider_id": provider_id,
        "title": sanitize_plain_text(str(item.get("title") or ""), collapse_whitespace=True)[:120] or None,
        "width": safe_w,
        "height": safe_h,
    }


def _validate_link_attachment(item: dict[str, Any]) -> dict[str, Any]:
    url = validate_external_url(item.get("url"), https_only=False)
    domain = (urlparse(url).hostname or "").lower()
    return {
        "type": "link",
        "url": url,
        "domain": domain,
        "title": sanitize_plain_text(str(item.get("title") or ""), collapse_whitespace=True)[:160] or domain,
        "description": sanitize_plain_text(str(item.get("description") or ""), collapse_whitespace=True)[:240] or None,
    }


def validate_attachments(raw_attachments: Any) -> list[dict[str, Any]]:
    """Validate and normalize a list of message attachments."""
    if raw_attachments is None:
        return []
    if not isinstance(raw_attachments, list):
        raise ValidationError(message="Attachments must be a list.")
    if len(raw_attachments) > MAX_ATTACHMENTS_PER_MESSAGE:
        raise ValidationError(
            message=f"A message may contain at most {MAX_ATTACHMENTS_PER_MESSAGE} attachments."
        )

    normalized: list[dict[str, Any]] = []
    for item in raw_attachments:
        if not isinstance(item, dict):
            raise ValidationError(message="Each attachment must be an object.")
        att_type = str(item.get("type") or item.get("media_type") or "").strip().lower()
        if att_type not in SUPPORTED_ATTACHMENT_TYPES:
            raise ValidationError(message=f"Unsupported attachment type: {att_type or 'unknown'}.")

        if att_type in {"movie", "tv"}:
            normalized.append(_validate_media_attachment(item, att_type))
        elif att_type == "gif":
            normalized.append(_validate_gif_attachment(item))
        else:
            normalized.append(_validate_link_attachment(item))
    return normalized
