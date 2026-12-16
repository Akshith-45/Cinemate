"""Country-aware Where-to-Watch provider service (Watchmode primary, TMDB automatic fallback)."""

from __future__ import annotations

import logging
import re
from typing import Any

from flask import current_app, has_app_context

from app.models.user_model import utc_now
from app.services import tmdb_service, watchmode_service
from app.utils.errors import AppError
from app.utils.validators import validate_country_code, validate_tmdb_id

logger = logging.getLogger(__name__)

PROVIDER_CATEGORY_MAP: tuple[tuple[str, str], ...] = (
    ("flatrate", "subscription"),
    ("free", "free"),
    ("ads", "free_with_ads"),
    ("rent", "rent"),
    ("buy", "buy"),
)

_PROVIDER_CANONICAL_ALIASES: dict[str, str] = {
    "netflix": "netflix",
    "netflix standard with ads": "netflix",
    "netflix basic with ads": "netflix",
    "amazon prime video": "primevideo",
    "amazon prime video with ads": "primevideo",
    "amazon prime": "primevideo",
    "prime video": "primevideo",
    "prime video free with ads": "primevideo",
    "amazon video": "amazonvideo",
    "amazon": "amazonvideo",
    "disney plus hotstar": "jiohotstar",
    "disney+ hotstar": "jiohotstar",
    "disney+hotstar": "jiohotstar",
    "hotstar": "jiohotstar",
    "jiohotstar": "jiohotstar",
    "jio hotstar": "jiohotstar",
    "jiocinema": "jiocinema",
    "jio cinema": "jiocinema",
    "apple tv": "appletv",
    "appletv": "appletv",
    "apple tv store": "appletv",
    "apple tv plus": "appletv",
    "apple tv+": "appletv",
    "appletv+": "appletv",
    "google play movies": "googleplay",
    "google play": "googleplay",
    "youtube": "youtube",
    "youtube movies": "youtube",
    "youtube tv": "youtube",
    "youtube free": "youtube",
    "youtube premium": "youtube",
    "sonyliv": "sonyliv",
    "sony liv": "sonyliv",
    "zee5": "zee5",
    "zee 5": "zee5",
    "lionsgate play": "lionsgateplay",
    "mubi": "mubi",
    "mx player": "mxplayer",
    "amazon mx player": "mxplayer",
    "crunchyroll": "crunchyroll",
    "crunchyroll premium": "crunchyroll",
    "sun nxt": "sunnxt",
    "hungama play": "hungamaplay",
    "eros now": "erosnow",
    "bookmyshow": "bookmyshow",
    "vi movies and tv": "vimoviesandtv",
    "hbo max": "max",
    "max": "max",
    "hulu": "hulu",
    "peacock": "peacock",
    "peacock premium": "peacock",
    "paramount plus": "paramountplus",
    "paramount+": "paramountplus",
}


def _default_watch_country() -> str:
    if has_app_context():
        val = str(current_app.config.get("WATCH_PROVIDERS_DEFAULT_COUNTRY", "IN")).strip().upper()
        if val:
            return val
    return "IN"


def _tmdb_image_base_url() -> str:
    if has_app_context():
        val = str(current_app.config.get("TMDB_IMAGE_BASE_URL", "https://image.tmdb.org/t/p")).strip().rstrip("/")
        if val:
            return val
    return "https://image.tmdb.org/t/p"


def _build_full_logo_url(validated_logo: str | None) -> str | None:
    if not validated_logo:
        return None
    if validated_logo.startswith(("http://", "https://")):
        return validated_logo
    if validated_logo.startswith("/"):
        return f"{_tmdb_image_base_url()}/w92{validated_logo}"
    return None


def _canonical_provider_key(name: str) -> str:
    lowered = re.sub(r"\s+", " ", name.strip().lower())
    if lowered in _PROVIDER_CANONICAL_ALIASES:
        return _PROVIDER_CANONICAL_ALIASES[lowered]
    compact = re.sub(r"[^a-z0-9]", "", lowered)
    for alias, canonical in _PROVIDER_CANONICAL_ALIASES.items():
        if re.sub(r"[^a-z0-9]", "", alias) == compact:
            return canonical
    return compact


def _get_tmdb_provider_logo_lookup(media_type: str, country: str) -> dict[str, dict[str, str]]:
    """
    Build a cached mapping of TMDB provider_id and canonical_key -> verified TMDB logo_path.

    Called only when Watchmode offers lack usable logos or when TMDB fallback needs a missing logo.
    Never fails the caller if TMDB is unavailable.
    """
    empty: dict[str, dict[str, str]] = {"by_id": {}, "by_key": {}}
    if not has_app_context() or not str(current_app.config.get("TMDB_ACCESS_TOKEN", "")).strip():
        return empty
    try:
        catalog = (
            tmdb_service.get_movie_provider_catalog(watch_region=country)
            if media_type == "movie"
            else tmdb_service.get_tv_provider_catalog(watch_region=country)
        )
    except AppError:
        return empty

    results = catalog.get("results") if isinstance(catalog, dict) else None
    if not isinstance(results, list):
        return empty

    by_id: dict[str, str] = {}
    by_key: dict[str, str] = {}
    for item in results:
        if not isinstance(item, dict):
            continue
        pid = item.get("provider_id")
        pname = item.get("provider_name")
        logo_path = watchmode_service.is_verified_image_url(item.get("logo_path"))
        if not logo_path:
            continue
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
            by_id[str(pid)] = logo_path
        if isinstance(pname, str) and pname.strip():
            key = _canonical_provider_key(pname.strip())
            by_key.setdefault(key, logo_path)

    return {"by_id": by_id, "by_key": by_key}


def _extract_expected_metadata(tmdb_id: int, media_type: str) -> tuple[list[str], int | None]:
    """Read lightweight TMDB metadata (cached when available) for Watchmode cross-verification."""
    if not has_app_context() or not str(current_app.config.get("TMDB_ACCESS_TOKEN", "")).strip():
        return [], None
    try:
        details = (
            tmdb_service.get_movie_details(tmdb_id)
            if media_type == "movie"
            else tmdb_service.get_tv_details(tmdb_id)
        )
    except AppError:
        return [], None

    titles: list[str] = []
    for key in ("title", "original_title", "name", "original_name"):
        val = details.get(key)
        if isinstance(val, str) and val.strip() and val.strip() not in titles:
            titles.append(val.strip())

    raw_date = details.get("release_date") if media_type == "movie" else details.get("first_air_date")
    year: int | None = None
    if isinstance(raw_date, str) and len(raw_date.strip()) >= 4 and raw_date.strip()[:4].isdigit():
        year = int(raw_date.strip()[:4])
    return titles, year


def _build_legacy_results(categorized: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    total_count = sum(len(items) for items in categorized.values())
    if total_count <= 0:
        return {}
    legacy_results: dict[str, Any] = {}
    for tmdb_key, category in PROVIDER_CATEGORY_MAP:
        if categorized[category]:
            legacy_results[tmdb_key] = categorized[category]
    return legacy_results


def _build_watchmode_primary_categories(
    offers: list[dict[str, Any]],
    *,
    tmdb_id: int,
    media_type: str,
    country: str,
    last_updated: str,
) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    """
    Normalize and deduplicate Watchmode offers per category while resolving verified logos.

    Uses Watchmode logos first and falls back to TMDB's provider catalog only for offers
    missing a usable Watchmode logo. Returns (categorized_providers, used_tmdb_logo_fallback).
    """
    categorized: dict[str, list[dict[str, Any]]] = {
        category: [] for _, category in PROVIDER_CATEGORY_MAP
    }
    deduped_index: dict[tuple[str, str], int] = {}

    needs_tmdb_logo = any(
        not watchmode_service.is_verified_image_url(offer.get("logo_url"))
        for offer in offers
        if isinstance(offer, dict) and offer.get("category") in categorized
    )
    tmdb_logos = (
        _get_tmdb_provider_logo_lookup(media_type, country)
        if needs_tmdb_logo
        else {"by_id": {}, "by_key": {}}
    )
    used_tmdb_logo_fallback = False

    for offer in offers:
        category = offer.get("category")
        provider_name = offer.get("provider_name")
        if category not in categorized or not isinstance(provider_name, str) or not provider_name.strip():
            continue

        cleaned_name = provider_name.strip()
        canonical_key = _canonical_provider_key(cleaned_name)
        dedupe_key = (canonical_key, category)
        direct_url = offer.get("destination_url")

        wm_logo = watchmode_service.is_verified_image_url(offer.get("logo_url"))
        if wm_logo:
            logo_path: str | None = wm_logo
            logo_url = _build_full_logo_url(wm_logo)
            logo_source = "watchmode"
        else:
            tmdb_logo_path = tmdb_logos["by_key"].get(canonical_key)
            if not tmdb_logo_path and canonical_key == "amazonvideo":
                tmdb_logo_path = tmdb_logos["by_key"].get("primevideo")
            if tmdb_logo_path:
                used_tmdb_logo_fallback = True
                logo_path = tmdb_logo_path
                logo_url = _build_full_logo_url(tmdb_logo_path)
                logo_source = "tmdb"
            else:
                logo_path = None
                logo_url = None
                logo_source = "none"

        entry = {
            "provider_id": offer.get("source_id") or f"wm-{canonical_key}",
            "canonical_id": canonical_key,
            "provider_name": cleaned_name,
            "logo_path": logo_path,
            "logo_url": logo_url,
            "logo_source": logo_source,
            "category": category,
            "country": country,
            "destination_url": direct_url,
            "direct_link_available": bool(direct_url),
            "ios_url": offer.get("ios_url"),
            "android_url": offer.get("android_url"),
            "source": "watchmode",
            "last_updated": last_updated,
        }

        if dedupe_key in deduped_index:
            existing_pos = deduped_index[dedupe_key]
            existing_entry = categorized[category][existing_pos]
            existing_score = (
                2 if existing_entry.get("destination_url") else 0
            ) + (1 if existing_entry.get("logo_url") else 0)
            candidate_score = (2 if direct_url else 0) + (1 if logo_url else 0)
            if candidate_score > existing_score:
                categorized[category][existing_pos] = entry
            continue

        deduped_index[dedupe_key] = len(categorized[category])
        categorized[category].append(entry)

    return categorized, used_tmdb_logo_fallback


def _build_tmdb_fallback_categories(
    *,
    tmdb_id: int,
    media_type: str,
    country: str,
    last_updated: str,
) -> dict[str, list[dict[str, Any]]]:
    """Fetch TMDB provider availability and logos during fallback, never exposing intermediary links."""
    raw_tmdb = (
        tmdb_service.get_movie_watch_providers(tmdb_id, region=country)
        if media_type == "movie"
        else tmdb_service.get_tv_watch_providers(tmdb_id, region=country)
    )
    region_data = raw_tmdb.get("results") if isinstance(raw_tmdb, dict) else {}
    if not isinstance(region_data, dict):
        region_data = {}

    categorized: dict[str, list[dict[str, Any]]] = {
        category: [] for _, category in PROVIDER_CATEGORY_MAP
    }
    catalog_lookup: dict[str, dict[str, str]] | None = None

    for tmdb_key, category in PROVIDER_CATEGORY_MAP:
        raw_items = region_data.get(tmdb_key)
        if not isinstance(raw_items, list):
            continue

        deduped_index: dict[str, int] = {}
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            provider_id = entry.get("provider_id")
            provider_name = entry.get("provider_name")
            if (
                not isinstance(provider_id, int)
                or isinstance(provider_id, bool)
                or provider_id <= 0
                or not isinstance(provider_name, str)
                or not provider_name.strip()
            ):
                continue

            cleaned_name = provider_name.strip()
            canonical_key = _canonical_provider_key(cleaned_name)

            cleaned_logo = watchmode_service.is_verified_image_url(entry.get("logo_path"))
            if not cleaned_logo:
                if catalog_lookup is None:
                    catalog_lookup = _get_tmdb_provider_logo_lookup(media_type, country)
                cleaned_logo = catalog_lookup["by_id"].get(str(provider_id)) or catalog_lookup[
                    "by_key"
                ].get(canonical_key)

            logo_url = _build_full_logo_url(cleaned_logo)

            # Never use TMDB or JustWatch intermediary URLs as provider destinations
            normalized_item = {
                "provider_id": provider_id,
                "canonical_id": canonical_key,
                "provider_name": cleaned_name,
                "logo_path": cleaned_logo,
                "logo_url": logo_url,
                "logo_source": "tmdb" if logo_url else "none",
                "category": category,
                "country": country,
                "destination_url": None,
                "direct_link_available": False,
                "ios_url": None,
                "android_url": None,
                "source": "tmdb",
                "last_updated": last_updated,
            }

            if canonical_key in deduped_index:
                existing_pos = deduped_index[canonical_key]
                if not categorized[category][existing_pos].get("logo_url") and logo_url:
                    categorized[category][existing_pos] = normalized_item
                continue

            deduped_index[canonical_key] = len(categorized[category])
            categorized[category].append(normalized_item)

    return categorized


def _build_prioritized_watch_providers(
    *,
    tmdb_id: int,
    media_type: str,
    country: str,
) -> dict[str, Any]:
    """Resolve streaming availability with Watchmode as primary source and TMDB as automatic fallback."""
    wm_result = watchmode_service.get_title_streaming_links(
        tmdb_id=tmdb_id,
        media_type=media_type,
        country=country,
        metadata_loader=lambda: _extract_expected_metadata(tmdb_id, media_type),
    )
    quota_status = wm_result.get("quota_status") or watchmode_service.get_watchmode_status()

    # 1. Watchmode Primary Path (skip TMDB watch-providers entirely when Watchmode has offers)
    wm_offers = wm_result.get("offers") or []
    if wm_result.get("matched") and len(wm_offers) > 0:
        last_updated = wm_result.get("last_updated") or utc_now().isoformat()
        categorized, used_tmdb_logo_fallback = _build_watchmode_primary_categories(
            wm_offers,
            tmdb_id=tmdb_id,
            media_type=media_type,
            country=country,
            last_updated=last_updated,
        )
        total_count = sum(len(items) for items in categorized.values())
        direct_links_count = sum(
            1 for items in categorized.values() for item in items if item.get("destination_url")
        )
        return {
            "tmdb_id": tmdb_id,
            "media_type": media_type,
            "country": country,
            "region": country,
            "available": total_count > 0,
            "total_count": total_count,
            "direct_links_count": direct_links_count,
            "tmdb_link": None,
            "providers": categorized,
            "results": _build_legacy_results(categorized),
            "selected_source": "watchmode",
            "sources_used": ["watchmode"],
            "cache_hit": bool(wm_result.get("cache_hit", False)),
            "fallback": {
                "triggered": False,
                "reason": None,
                "primary_source": "watchmode",
                "active_source": "watchmode",
            },
            "quota_status": quota_status,
            "last_updated": last_updated,
            "attribution": {
                "watchmode": {
                    "used": True,
                    "required": True,
                    "text": "Streaming availability powered by Watchmode",
                    "url": "https://www.watchmode.com",
                },
                "tmdb": {
                    "used": used_tmdb_logo_fallback,
                    "required": used_tmdb_logo_fallback,
                    "text": "Streaming availability and provider logos via TMDB",
                    "url": "https://www.themoviedb.org",
                },
            },
        }

    # 2. Automatic TMDB Fallback Path
    fallback_reason = wm_result.get("reason") or "no_watchmode_offers"
    last_updated = utc_now().isoformat()
    categorized = _build_tmdb_fallback_categories(
        tmdb_id=tmdb_id,
        media_type=media_type,
        country=country,
        last_updated=last_updated,
    )
    total_count = sum(len(items) for items in categorized.values())

    return {
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "country": country,
        "region": country,
        "available": total_count > 0,
        "total_count": total_count,
        "direct_links_count": 0,
        "tmdb_link": None,
        "providers": categorized,
        "results": _build_legacy_results(categorized),
        "selected_source": "tmdb",
        "sources_used": ["tmdb"],
        "cache_hit": False,
        "fallback": {
            "triggered": True,
            "reason": fallback_reason,
            "primary_source": "watchmode",
            "active_source": "tmdb",
        },
        "quota_status": quota_status,
        "last_updated": last_updated,
        "attribution": {
            "watchmode": {
                "used": False,
                "required": False,
                "text": "Streaming availability powered by Watchmode",
                "url": "https://www.watchmode.com",
            },
            "tmdb": {
                "used": True,
                "required": True,
                "text": "Streaming availability and provider logos via TMDB",
                "url": "https://www.themoviedb.org",
            },
        },
    }


def get_watch_providers_debug_status() -> dict[str, Any]:
    """Return secret-free diagnostics showing provider priority, quota, and fallback state."""
    wm_status = watchmode_service.get_watchmode_status()
    tmdb_configured = bool(
        has_app_context() and str(current_app.config.get("TMDB_ACCESS_TOKEN", "")).strip()
    )
    active_source = "watchmode" if wm_status["state"] == "available" else "tmdb"
    return {
        "provider_priority": ["watchmode", "tmdb"],
        "default_country": _default_watch_country(),
        "active_primary_available": wm_status["state"] == "available",
        "expected_source": active_source,
        "watchmode": wm_status,
        "tmdb": {
            "configured": tmdb_configured,
            "role": "fallback",
        },
    }


def get_movie_watch_providers(tmdb_id: Any, country: str | None = None) -> dict[str, Any]:
    """Fetch and categorize movie watch providers for a validated ISO country code."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    target_country = _default_watch_country() if country is None else country
    validated_country = validate_country_code(target_country, field_name="country")
    return _build_prioritized_watch_providers(
        tmdb_id=tid,
        media_type="movie",
        country=validated_country,
    )


def get_tv_watch_providers(tmdb_id: Any, country: str | None = None) -> dict[str, Any]:
    """Fetch and categorize TV watch providers for a validated ISO country code."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    target_country = _default_watch_country() if country is None else country
    validated_country = validate_country_code(target_country, field_name="country")
    return _build_prioritized_watch_providers(
        tmdb_id=tid,
        media_type="tv",
        country=validated_country,
    )
