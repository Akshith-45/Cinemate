"""Search intelligence for franchise continuations and natural-language discovery (Phase 1)."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.services import tmdb_service
from app.utils.errors import AppError, ValidationError
from app.utils.release_eligibility import filter_released_items

logger = logging.getLogger(__name__)

_LANG_KEYWORDS: dict[str, tuple[str, str]] = {
    "hindi": ("hi", "Hindi"),
    "bollywood": ("hi", "Hindi"),
    "telugu": ("te", "Telugu"),
    "tollywood": ("te", "Telugu"),
    "tamil": ("ta", "Tamil"),
    "kollywood": ("ta", "Tamil"),
    "malayalam": ("ml", "Malayalam"),
    "korean": ("ko", "Korean"),
    "japanese": ("ja", "Japanese"),
    "anime": ("ja", "Japanese"),
    "french": ("fr", "French"),
    "spanish": ("es", "Spanish"),
}

_GENRE_KEYWORDS: dict[str, tuple[int, str]] = {
    "action": (28, "Action"),
    "adventure": (12, "Adventure"),
    "animation": (16, "Animation"),
    "animated": (16, "Animation"),
    "anime": (16, "Animation"),
    "comedy": (35, "Comedy"),
    "comedies": (35, "Comedy"),
    "funny": (35, "Comedy"),
    "crime": (80, "Crime"),
    "documentary": (99, "Documentary"),
    "drama": (18, "Drama"),
    "family": (10751, "Family"),
    "fantasy": (14, "Fantasy"),
    "history": (36, "History"),
    "historical": (36, "History"),
    "horror": (27, "Horror"),
    "supernatural": (27, "Horror"),
    "mystery": (9648, "Mystery"),
    "romance": (10749, "Romance"),
    "romantic": (10749, "Romance"),
    "sci-fi": (878, "Science Fiction"),
    "scifi": (878, "Science Fiction"),
    "science fiction": (878, "Science Fiction"),
    "thriller": (53, "Thriller"),
    "thrillers": (53, "Thriller"),
    "war": (10752, "War"),
}

_INTENT_STOPWORDS = re.compile(
    r"\b(?:recommend|suggest|find|show|give|me|movies?|films?|shows?|please|best|top|good|great|some|with)\b",
    re.IGNORECASE,
)


def _parse_search_intent(query: str) -> dict[str, Any]:
    lower = query.lower()
    lang_code = None
    lang_label = None
    for kw, (code, label) in _LANG_KEYWORDS.items():
        if re.search(rf"\b{re.escape(kw)}\b", lower):
            lang_code = code
            lang_label = label
            break

    genre_ids: list[int] = []
    genre_labels: list[str] = []
    for kw, (gid, label) in _GENRE_KEYWORDS.items():
        if re.search(rf"\b{re.escape(kw)}\b", lower) and gid not in genre_ids:
            genre_ids.append(gid)
            genre_labels.append(label)

    is_classic = bool(re.search(r"\b(?:classic|classics|old|older|90s|80s)\b", lower))
    is_recent = bool(re.search(r"\b(?:new|newer|recent|latest|modern)\b", lower))

    stripped = _INTENT_STOPWORDS.sub(" ", lower)
    stripped = " ".join(stripped.split())
    is_intent_query = bool(
        (lang_code and genre_ids)
        or (len(genre_ids) >= 1 and re.search(r"\b(?:recommend|suggest|best|top|movies?|films?)\b", lower))
    )

    return {
        "is_intent_query": is_intent_query,
        "language_code": lang_code,
        "language_label": lang_label,
        "genre_ids": genre_ids[:3],
        "genre_labels": genre_labels[:3],
        "is_classic": is_classic,
        "is_recent": is_recent,
        "residual_query": stripped,
    }


def intelligent_search_movies(
    *,
    query: Any,
    page: Any = 1,
    year: Any = None,
    language: str = "en-US",
    region: str = "US",
    media_type: str = "movie",
    with_original_language: str | None = None,
) -> dict[str, Any]:
    """Search movies/TV with franchise-continuation detection and natural-language intent parsing."""
    if not isinstance(query, str) or not query.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"query": "Search query is required."},
        )
    mtype = (media_type or "movie").strip().lower()
    if mtype not in {"movie", "tv", "all"}:
        raise ValidationError(
            message="Validation failed",
            errors={"media_type": "Must be 'all', 'movie', or 'tv'."},
        )

    cleaned_q = query.strip()
    explicit_lang = (
        str(with_original_language).strip().lower()[:5]
        if with_original_language is not None and str(with_original_language).strip()
        else None
    )
    intent = _parse_search_intent(cleaned_q)

    if intent["is_intent_query"]:
        effective_original_lang = explicit_lang or intent["language_code"]
        if mtype == "tv":
            tv_kwargs: dict[str, Any] = {
                "page": page,
                "genre_ids": intent["genre_ids"] or None,
                "with_original_language": effective_original_lang,
                "sort_by": "vote_average.desc" if effective_original_lang else "popularity.desc",
                "vote_average_gte": 6.0,
                "language": language,
            }
            if year:
                tv_kwargs["first_air_date_year"] = year
            tv_res = tmdb_service.discover_tv(**tv_kwargs)
            results = [{**r, "media_type": "tv"} for r in ((tv_res or {}).get("results") or []) if isinstance(r, dict)]
            parts_desc = [p for p in [intent["language_label"], " & ".join(intent["genre_labels"])] if p]
            intent_summary = " ".join(parts_desc).strip() or cleaned_q
            return {
                "results": results,
                "page": (tv_res or {}).get("page", 1),
                "total_pages": (tv_res or {}).get("total_pages", 1),
                "total_results": (tv_res or {}).get("total_results", len(results)),
                "search_mode": "intent_discovery",
                "intent": {
                    "summary": f"Showing {intent_summary} TV shows",
                    "language": intent["language_code"],
                    "genres": intent["genre_labels"],
                },
                "franchise_context": None,
                "related_continuations": [],
            }

        disc_kwargs: dict[str, Any] = {
            "page": page,
            "genre_ids": intent["genre_ids"] or None,
            "with_original_language": effective_original_lang,
            "sort_by": "vote_average.desc" if effective_original_lang else "popularity.desc",
            "vote_average_gte": 6.0,
            "language": language,
            "region": region,
        }
        if intent["is_classic"]:
            disc_kwargs["primary_release_date_lte"] = "2008-12-31"
        elif intent["is_recent"]:
            disc_kwargs["primary_release_date_gte"] = "2019-01-01"
        if year:
            disc_kwargs["year"] = year

        discover_res = tmdb_service.discover_movies(**disc_kwargs)
        results = [{**r, "media_type": "movie"} for r in ((discover_res or {}).get("results") or []) if isinstance(r, dict)]
        if mtype == "all":
            try:
                tv_res = tmdb_service.discover_tv(
                    page=page,
                    genre_ids=intent["genre_ids"] or None,
                    with_original_language=effective_original_lang,
                    sort_by=disc_kwargs["sort_by"],
                    vote_average_gte=6.0,
                    first_air_date_year=year,
                    language=language,
                )
                tv_items = [{**r, "media_type": "tv"} for r in ((tv_res or {}).get("results") or []) if isinstance(r, dict)]
                results = sorted(
                    results + tv_items,
                    key=lambda x: float(x.get("popularity") or 0.0),
                    reverse=True,
                )[:20]
            except AppError:
                pass
        parts_desc = []
        if intent["language_label"]:
            parts_desc.append(intent["language_label"])
        if intent["genre_labels"]:
            parts_desc.append(" & ".join(intent["genre_labels"]))
        intent_summary = " ".join(parts_desc).strip() or cleaned_q
        return {
            "results": results,
            "page": (discover_res or {}).get("page", 1),
            "total_pages": (discover_res or {}).get("total_pages", 1),
            "total_results": (discover_res or {}).get("total_results", len(results)),
            "search_mode": "intent_discovery",
            "intent": {
                "summary": f"Showing {intent_summary} {'movies & TV shows' if mtype == 'all' else 'movies'}",
                "language": intent["language_code"],
                "genres": intent["genre_labels"],
            },
            "franchise_context": None,
            "related_continuations": [],
        }

    if mtype == "tv":
        search_res = tmdb_service.search_tv(
            query=cleaned_q,
            page=page,
            first_air_date_year=year,
            language=language,
        )
        results = [{**r, "media_type": "tv"} for r in ((search_res or {}).get("results") or []) if isinstance(r, dict)]
        if explicit_lang:
            results = [
                r for r in results
                if str(r.get("original_language") or "").strip().lower() == explicit_lang
            ]
        return {
            "results": results,
            "page": (search_res or {}).get("page", 1),
            "total_pages": (search_res or {}).get("total_pages", 1),
            "total_results": (search_res or {}).get("total_results", len(results)),
            "search_mode": "tv_search",
            "intent": None,
            "franchise_context": None,
            "related_continuations": [],
        }

    if mtype == "all":
        search_res = tmdb_service.search_multi(
            query=cleaned_q,
            page=page,
            language=language,
            region=region,
        )
        raw_results = list((search_res or {}).get("results") or [])
        results = [
            r
            for r in raw_results
            if isinstance(r, dict) and r.get("media_type") in {"movie", "tv"}
        ]
        if year:
            year_prefix = str(year).strip()
            results = [
                r
                for r in results
                if str(r.get("release_date") or r.get("first_air_date") or "").startswith(year_prefix)
            ]
        if explicit_lang:
            results = [
                r for r in results
                if str(r.get("original_language") or "").strip().lower() == explicit_lang
            ]
        return {
            "results": results,
            "page": (search_res or {}).get("page", 1),
            "total_pages": (search_res or {}).get("total_pages", 1),
            "total_results": (search_res or {}).get("total_results", len(results)),
            "search_mode": "multi_search",
            "intent": None,
            "franchise_context": None,
            "related_continuations": [],
        }

    search_res = tmdb_service.search_movies(
        query=cleaned_q,
        page=page,
        year=year,
        language=language,
        region=region,
    )
    results = [{**r, "media_type": "movie"} for r in ((search_res or {}).get("results") or []) if isinstance(r, dict)]
    existing_ids = {int(r["id"]) for r in results if isinstance(r, dict) and isinstance(r.get("id"), int)}

    franchise_context = None
    related_continuations: list[dict[str, Any]] = []

    if results:
        top_movie = results[0]
        top_id = top_movie.get("id")
        if isinstance(top_id, int):
            try:
                details = tmdb_service.get_movie_details(top_id, language=language)
                col = details.get("belongs_to_collection") if isinstance(details, dict) else None
                if isinstance(col, dict) and isinstance(col.get("id"), int):
                    col_data = tmdb_service.get_collection_details(col["id"], language=language)
                    parts = [
                        p
                        for p in (col_data.get("parts") or [])
                        if isinstance(p, dict) and isinstance(p.get("id"), int)
                    ]
                    parts.sort(key=lambda p: (str(p.get("release_date") or "9999-12-31"), int(p["id"])))
                    top_idx = next((i for i, p in enumerate(parts) if int(p["id"]) == top_id), None)
                    franchise_context = {
                        "collection_id": col["id"],
                        "collection_name": col.get("name") or col_data.get("name") or "",
                        "parts_count": len(parts),
                    }
                    for idx, part in enumerate(parts):
                        pid = int(part["id"])
                        if pid == top_id:
                            continue
                        if top_idx is not None and idx == top_idx + 1:
                            rel_label = "Direct Sequel"
                            expl = f"Direct sequel to {top_movie.get('title', 'this title')}."
                        elif top_idx is not None and idx == top_idx - 1:
                            rel_label = "Prequel"
                            expl = f"Prequel to {top_movie.get('title', 'this title')}."
                        else:
                            rel_label = "Same Franchise"
                            expl = f"Part of {franchise_context['collection_name'] or 'this series'}."
                        related_continuations.append(
                            {
                                **part,
                                "tmdb_id": pid,
                                "media_type": "movie",
                                "relationship_label": rel_label,
                                "explanation": expl,
                            }
                        )
                        if pid not in existing_ids:
                            results.append(part)
                            existing_ids.add(pid)
            except AppError:
                pass

    eligible_continuations = filter_released_items(related_continuations)
    if explicit_lang:
        results = [
            r for r in results
            if str(r.get("original_language") or "").strip().lower() == explicit_lang
        ]
        eligible_continuations = [
            r for r in eligible_continuations
            if str(r.get("original_language") or "").strip().lower() == explicit_lang
        ]
    return {
        "results": results,
        "page": (search_res or {}).get("page", 1),
        "total_pages": (search_res or {}).get("total_pages", 1),
        "total_results": (search_res or {}).get("total_results", len(results)),
        "search_mode": "title_and_franchise",
        "intent": None,
        "franchise_context": franchise_context,
        "related_continuations": eligible_continuations[:8],
    }
