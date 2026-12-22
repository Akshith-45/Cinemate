"""Personalised homepage recommendation sections service (Phase 3.6)."""

from __future__ import annotations

import math
from typing import Any

from app.services import (
    collaborative_service,
    hidden_gems_service,
    preference_service,
    recommendation_service,
    taste_profile_service,
)
from app.utils.errors import NotFoundError, ValidationError
from app.utils.release_eligibility import filter_released_items
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page

_ALLOWED_MEDIA_FILTERS = frozenset({"all", "movie", "tv"})

SECTION_DEFINITIONS: dict[str, dict[str, str]] = {
    "your_next_obsession": {
        "title": "Your Next Obsession",
        "subtitle": "Top hybrid picks tailored to your taste profile and similar viewers.",
    },
    "because_you_love_genres": {
        "title": "Because You Love These Genres",
        "subtitle": "Focused picks from your highest-affinity genres.",
    },
    "people_with_your_taste": {
        "title": "People With Your Taste Also Enjoyed",
        "subtitle": "Discoveries from CineMate viewers with matching rating patterns.",
    },
    "hidden_gems": {
        "title": "Hidden Gems for Your Taste",
        "subtitle": "Lesser-known, high-quality titles aligned with what you enjoy.",
    },
    "more_like_favourites": {
        "title": "More Like Your Favourite Movies",
        "subtitle": "Titles sharing storytelling patterns, themes, and tones with your top picks.",
    },
    "beyond_your_usual_genres": {
        "title": "Beyond Your Usual Genres",
        "subtitle": "Fresh genre territory matched to your favourite themes and creators.",
    },
    "directors_to_explore": {
        "title": "Directors You Should Explore",
        "subtitle": "Films and series from filmmakers aligned with your taste.",
    },
    "featuring_favourite_actors": {
        "title": "Featuring Actors You Love",
        "subtitle": "Titles starring actors from your favourite films and preferences.",
    },
    "more_from_favourite_franchises": {
        "title": "More From Your Favourite Franchises",
        "subtitle": "Sequels and connected chapters from series you started.",
    },
    "popular_in_preferred_languages": {
        "title": "Popular in Your Preferred Languages",
        "subtitle": "Top matches in the languages you watch and prefer.",
    },
    "continue_your_journey": {
        "title": "Continue Your Movie Journey",
        "subtitle": "Saved watchlist titles that match your current taste.",
    },
    "your_kind_of_cinema": {
        "title": "Your Kind of Cinema",
        "subtitle": "A balanced mix of movies and series picked for your overall vibe.",
    },
}


def _coerce_user_oid(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _dedupe_items(
    items: list[dict[str, Any]],
    seen_keys: set[tuple[str, int]],
    limit: int,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for item in items:
        key = (item["media_type"], int(item["tmdb_id"]))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


def get_personalised_homepage(
    user_id: Any,
    *,
    media_type: str = "all",
    section_limit: int = 8,
    allow_tmdb_fallback: bool = True,
) -> dict[str, Any]:
    """Generate non-overlapping personalised homepage sections from actual user signals."""
    oid = _coerce_user_oid(user_id)
    normalized_media = (media_type or "all").strip().lower()
    if normalized_media not in _ALLOWED_MEDIA_FILTERS:
        raise ValidationError(
            message="Validation failed",
            errors={"media_type": "Must be 'all', 'movie', or 'tv'."},
        )
    limit = int(validate_number_range(section_limit, "section_limit", min_val=1, max_val=20, integer_only=True))

    combined_vector = preference_service.get_combined_taste_vector(oid)
    taste_profile = taste_profile_service.get_or_build_taste_profile(oid)
    has_taste = bool(combined_vector.get("ready_for_recommendations"))

    hybrid_res = recommendation_service.get_hybrid_recommendations(
        oid,
        media_type=normalized_media,
        page=1,
        limit=50,
        allow_tmdb_fallback=allow_tmdb_fallback,
    )
    hybrid_pool = hybrid_res.get("items") or []

    seen_keys: set[tuple[str, int]] = set()
    sections: list[dict[str, Any]] = []

    def _add_section(key: str, items: list[dict[str, Any]], *, custom_subtitle: str | None = None) -> None:
        eligible = filter_released_items(items)
        if not eligible:
            return
        meta = SECTION_DEFINITIONS[key]
        sections.append(
            {
                "key": key,
                "title": meta["title"],
                "subtitle": custom_subtitle or meta["subtitle"],
                "items": eligible,
                "count": len(eligible),
            }
        )

    # 1. Your Next Obsession (top hybrid recommendations; reserve room for other sections)
    obsession_items = _dedupe_items(hybrid_pool, seen_keys, min(limit, 6))
    _add_section(
        "your_next_obsession",
        obsession_items,
        custom_subtitle=(
            "Popular & trending starting points while we learn your taste."
            if not has_taste
            else None
        ),
    )

    # 2. Because You Love These Genres
    top_genres = [
        g["label"] for g in (taste_profile.get("preferred_genres") or []) if g.get("score", 0) > 0
    ]
    if not top_genres:
        explicit_genres = ((combined_vector.get("explicit_preferences") or {}).get("genres") or {}).get("positive") or []
        top_genres = [g["label"] for g in explicit_genres]

    if top_genres:
        primary_genre = top_genres[0]
        genre_pool = [
            item
            for item in hybrid_pool
            if any(
                (g.get("name") or "").lower() == primary_genre.lower()
                for g in (item.get("genres") or [])
                if isinstance(g, dict)
            )
            or float((item.get("dimension_scores") or {}).get("genres", 0.0)) > 0
        ]
        genre_items = _dedupe_items(genre_pool, seen_keys, limit)
        _add_section(
            "because_you_love_genres",
            genre_items,
            custom_subtitle=f"Tailored around your affinity for {primary_genre}.",
        )

    # 3. People With Your Taste Also Enjoyed (collaborative)
    collab_res = collaborative_service.get_collaborative_recommendations(
        oid,
        media_type=normalized_media,
        page=1,
        limit=25,
    )
    if collab_res.get("collaborative_ready"):
        collab_items = _dedupe_items(collab_res.get("items") or [], seen_keys, limit)
        _add_section("people_with_your_taste", collab_items)

    # 4. Hidden Gems for Your Taste
    gems_res = hidden_gems_service.get_hidden_gems(
        oid,
        media_type=normalized_media,
        exclude_keys=seen_keys,
        page=1,
        limit=min(limit, 5),
    )
    gem_items = _dedupe_items(gems_res.get("items") or [], seen_keys, min(limit, 5))
    _add_section("hidden_gems", gem_items)

    # 5. Directors You Should Explore (allocated before generic pattern/cinema buckets so director picks aren't starved)
    director_pool = [
        item
        for item in hybrid_pool
        if float((item.get("dimension_scores") or {}).get("directors", 0.0)) > 0
    ]
    _add_section("directors_to_explore", _dedupe_items(director_pool, seen_keys, min(limit, 4)))

    # 5b. More From Your Favourite Franchises (unwatched franchise continuations)
    franchise_pool = [item for item in hybrid_pool if item.get("franchise_continuation")]
    _add_section("more_from_favourite_franchises", _dedupe_items(franchise_pool, seen_keys, min(limit, 5)))

    # 5c. Featuring Actors You Love
    actor_pool = [
        item
        for item in hybrid_pool
        if float((item.get("dimension_scores") or {}).get("actors", 0.0)) > 0
    ]
    _add_section("featuring_favourite_actors", _dedupe_items(actor_pool, seen_keys, min(limit, 5)))

    # 5d. Popular in Your Preferred Languages
    lang_pool = [
        item
        for item in hybrid_pool
        if float((item.get("dimension_scores") or {}).get("languages", 0.0)) > 0
    ]
    _add_section("popular_in_preferred_languages", _dedupe_items(lang_pool, seen_keys, min(limit, 5)))

    # 5e. Continue Your Movie Journey (watchlist matches)
    watchlist_pool = [item for item in hybrid_pool if item.get("in_watchlist")]
    _add_section("continue_your_journey", _dedupe_items(watchlist_pool, seen_keys, min(limit, 4)))

    # 6. More Like Your Favourite Movies (themes / patterns / tones match)
    pattern_pool = [
        item
        for item in hybrid_pool
        if (
            float((item.get("dimension_scores") or {}).get("themes", 0.0)) > 0
            or float((item.get("dimension_scores") or {}).get("patterns", 0.0)) > 0
            or float((item.get("dimension_scores") or {}).get("tones", 0.0)) > 0
        )
    ]
    _add_section("more_like_favourites", _dedupe_items(pattern_pool, seen_keys, min(limit, 5)))

    # 7. Beyond Your Usual Genres (novelty / exploratory genres)
    dominant_genres = {g.lower() for g in top_genres[:2]}
    beyond_pool = [
        item
        for item in hybrid_pool
        if item.get("genres")
        and not any(
            (g.get("name") or "").lower() in dominant_genres
            for g in (item.get("genres") or [])
            if isinstance(g, dict)
        )
    ]
    if beyond_pool:
        for item in beyond_pool:
            if "new genre" not in (item.get("explanation") or "").lower():
                item["explanation"] = (
                    f"{item.get('explanation', '')} Introduces you to a new genre outside your usual picks.".strip()
                )
        _add_section("beyond_your_usual_genres", _dedupe_items(beyond_pool, seen_keys, min(limit, 5)))

    # 8. Your Kind of Cinema (remaining diversified candidates)
    _add_section("your_kind_of_cinema", _dedupe_items(hybrid_pool, seen_keys, min(limit, 5)))

    return {
        "user_id": str(oid),
        "media_type": normalized_media,
        "cold_start": not has_taste,
        "collaborative_ready": bool(collab_res.get("collaborative_ready")),
        "sections": sections,
        "total_unique_titles": len(seen_keys),
    }


def get_single_section(
    user_id: Any,
    section_key: str,
    *,
    media_type: str = "all",
    page: int = 1,
    limit: int = 12,
) -> dict[str, Any]:
    """Return a single personalised section with pagination."""
    if section_key not in SECTION_DEFINITIONS:
        raise NotFoundError(
            message=f"Unknown recommendation section '{section_key}'.",
            code="SECTION_NOT_FOUND",
        )
    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    if section_key == "hidden_gems":
        res = hidden_gems_service.get_hidden_gems(
            user_id,
            media_type=media_type,
            page=validated_page,
            limit=validated_limit,
        )
        return {
            "key": section_key,
            **SECTION_DEFINITIONS[section_key],
            **res,
        }

    homepage = get_personalised_homepage(
        user_id,
        media_type=media_type,
        section_limit=20,
    )
    matched = next((s for s in homepage["sections"] if s["key"] == section_key), None)
    all_items = matched["items"] if matched else []
    total = len(all_items)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit

    return {
        "key": section_key,
        **SECTION_DEFINITIONS[section_key],
        "items": all_items[start : start + validated_limit],
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
        "cold_start": homepage["cold_start"],
    }
