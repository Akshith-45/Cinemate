"""Movie & TV relationship detection and unified intelligent recommendation feed."""

from __future__ import annotations

import concurrent.futures
import logging
import re
from datetime import datetime, timezone
from typing import Any

from flask import current_app, has_app_context

from app.extensions import mongo
from app.models.movie_cache_model import get_cached_response, upsert_cache_entry
from app.models.movie_feature_model import (
    MOVIE_FEATURES_COLLECTION,
    get_movie_feature,
    list_movie_features,
    upsert_movie_feature,
)
from app.models.user_movie_state_model import list_user_movie_states
from app.services import (
    movie_feature_service,
    recommendation_feedback_service,
    tmdb_service,
)
from app.services.tv_recommendation_service import (
    analyze_tv_source_identity,
    evaluate_and_score_tv_candidate,
)
from app.utils.errors import AppError
from app.utils.release_eligibility import is_title_released
from app.utils.validators import validate_media_type, validate_tmdb_id

logger = logging.getLogger(__name__)

# Verified connected universes mapped by TMDB collection IDs (continuities kept strictly separate)
CONNECTED_UNIVERSES: tuple[dict[str, Any], ...] = (
    {
        "key": "mcu",
        "name": "Marvel Cinematic Universe",
        "collection_ids": {
            86311,   # The Avengers
            131292,  # Iron Man
            131295,  # Captain America
            131296,  # Thor
            284433,  # Guardians of the Galaxy
            422834,  # Ant-Man
            529892,  # Black Panther
            618529,  # Doctor Strange
            531241,  # Spider-Man (MCU / Homecoming)
            623911,  # Captain Marvel
        },
        "priority_sibling_collections": [86311, 131295, 131292, 131296],
        "crossover_tmdb_ids": {634649},  # Spider-Man: No Way Home
    },
    {
        "key": "spider_man_raimi",
        "name": "Spider-Man (Sam Raimi Trilogy)",
        "collection_ids": {556},
        "bridge_tmdb_ids": {634649},
    },
    {
        "key": "spider_man_webb",
        "name": "The Amazing Spider-Man (Marc Webb Continuity)",
        "collection_ids": {125574},
        "bridge_tmdb_ids": {634649},
    },
    {
        "key": "spider_verse",
        "name": "Spider-Verse Animated Continuity",
        "collection_ids": {573436},
    },
    {
        "key": "dc_dark_knight",
        "name": "The Dark Knight Trilogy (Christopher Nolan Continuity)",
        "collection_ids": {263},
    },
    {
        "key": "dceu",
        "name": "DC Extended Universe",
        "collection_ids": {209131, 468552, 573693, 724848, 531242},
        "priority_sibling_collections": [209131, 468552, 573693],
    },
    {
        "key": "dc_the_batman",
        "name": "The Batman (Matt Reeves Continuity)",
        "collection_ids": {948485},
    },
    {
        "key": "wizarding_world",
        "name": "Wizarding World (Harry Potter & Fantastic Beasts)",
        "collection_ids": {1241, 435259},
        "priority_sibling_collections": [1241, 435259],
    },
    {
        "key": "middle_earth",
        "name": "Middle-earth (The Lord of the Rings & The Hobbit)",
        "collection_ids": {119, 121938},
        "priority_sibling_collections": [119, 121938],
    },
    {
        "key": "conjuring_universe",
        "name": "The Conjuring Universe",
        "collection_ids": {313086, 402074, 527495},
        "priority_sibling_collections": [313086, 402074, 527495],
    },
    {
        "key": "star_wars",
        "name": "Star Wars Saga",
        "collection_ids": {10},
    },
    {
        "key": "john_wick",
        "name": "John Wick Universe",
        "collection_ids": {404609},
    },
    {
        "key": "jurassic",
        "name": "Jurassic Park & Jurassic World",
        "collection_ids": {328},
    },
    {
        "key": "fast_furious",
        "name": "Fast & Furious Saga",
        "collection_ids": {9485},
    },
    {
        "key": "mission_impossible",
        "name": "Mission: Impossible",
        "collection_ids": {87359},
    },
    {
        "key": "toy_story",
        "name": "Toy Story",
        "collection_ids": {10194},
    },
    {
        "key": "shrek",
        "name": "Shrek",
        "collection_ids": {2150},
    },
    {
        "key": "baahubali",
        "name": "Baahubali",
        "collection_ids": {455301},
    },
)

# Strict 7-tier relationship priority order for the unified feed
# 1. Prequels -> 2. Sequels -> 3. Same Franchise / Universe -> 4. Related Characters ->
# 5. Same Language -> 6. Same Director -> 7. Combined Cast Similarity
SECTION_META: dict[str, dict[str, Any]] = {
    "prequel": {
        "title": "Prequels",
        "subtitle": "Direct prequels in this storyline.",
        "priority": 1,
    },
    "direct_sequel": {
        "title": "Sequels",
        "subtitle": "Direct sequels continuing this story.",
        "priority": 2,
    },
    "same_franchise": {
        "title": "Same Franchise / Cinematic Universe",
        "subtitle": "Official franchise and connected universe entries.",
        "priority": 3,
    },
    "same_universe": {
        "title": "Same Franchise / Cinematic Universe",
        "subtitle": "Connected films in the same continuity or story world.",
        "priority": 3,
    },
    "related_characters": {
        "title": "Related Characters",
        "subtitle": "Crossovers, spin-offs, and shared fictional characters.",
        "priority": 4,
    },
    "same_director": {
        "title": "Same Director",
        "subtitle": "Verified films directed by the same filmmaker.",
        "priority": 5,
    },
    "combined_cast": {
        "title": "Combined Cast Similarity",
        "subtitle": "Ranked by shared lead and recurring cast combinations.",
        "priority": 6,
    },
    "same_language": {
        "title": "Same Language",
        "subtitle": "Thematically and stylistically aligned films in the same language.",
        "priority": 7,
    },
}

_LANGUAGE_NAMES: dict[str, str] = {
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
    "ml": "Malayalam",
    "kn": "Kannada",
    "bn": "Bengali",
    "mr": "Marathi",
    "pa": "Punjabi",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "fr": "French",
    "es": "Spanish",
    "de": "German",
    "it": "Italian",
    "zh": "Chinese",
}

_TMDB_GENRE_NAMES: dict[int, str] = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Sci-Fi",
    53: "Thriller",
    10752: "War",
    37: "Western",
}

_GENERIC_CHARACTER_STOPWORDS: set[str] = {
    "uncredited",
    "voice",
    "self",
    "himself",
    "herself",
    "cameo",
    "archive footage",
    "additional voices",
    "narrator",
    "young",
    "teen",
    "old",
    "man",
    "woman",
    "boy",
    "girl",
    "guard",
    "soldier",
    "cop",
    "officer",
    "doctor",
    "nurse",
    "waiter",
    "driver",
    "scientist",
    "agent",
    "reporter",
    "student",
    "teacher",
    "unknown",
}

_DIRECT_SEQUEL_TITLE_HINTS = re.compile(
    r"\b(2|3|4|5|ii|iii|iv|part\s*2|part\s*ii|chapter\s*2|conclusion|endgame|reloaded|revolutions|returns)\b",
    re.IGNORECASE,
)


def _find_universes_for_item(tmdb_id: int, collection_id: int | None) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for uni in CONNECTED_UNIVERSES:
        if collection_id and collection_id in uni.get("collection_ids", set()):
            matched.append(uni)
        elif tmdb_id in uni.get("crossover_tmdb_ids", set()) or tmdb_id in uni.get("bridge_tmdb_ids", set()):
            matched.append(uni)
    return matched


def _safe_year(release_date: Any) -> int | None:
    if isinstance(release_date, str) and len(release_date.strip()) >= 4 and release_date.strip()[:4].isdigit():
        return int(release_date.strip()[:4])
    return None


def _extract_character_aliases(character_str: Any) -> set[str]:
    """Extract normalized fictional character names/aliases from a TMDB character string."""
    if not isinstance(character_str, str) or not character_str.strip():
        return set()
    cleaned = re.sub(r"\([^)]*\)", "", character_str).strip()
    parts = re.split(r"[/,;]+", cleaned)
    aliases: set[str] = set()
    for part in parts:
        token = re.sub(r"\s+", " ", part).strip(" -'\".").lower()
        if len(token) < 4 or token in _GENERIC_CHARACTER_STOPWORDS:
            continue
        aliases.add(token)
    return aliases


def _character_match(target_aliases: set[str], candidate_char_str: Any) -> str | None:
    """Return the matched character display name if two character alias sets share a fictional character."""
    if not target_aliases:
        return None
    cand_aliases = _extract_character_aliases(candidate_char_str)
    if not cand_aliases:
        return None
    overlap = target_aliases & cand_aliases
    if overlap:
        best = max(overlap, key=len)
        return best.title()
    for ta in target_aliases:
        for ca in cand_aliases:
            if len(ta) >= 6 and len(ca) >= 6 and (ta in ca or ca in ta):
                return (ta if len(ta) >= len(ca) else ca).title()
    return None


def _normalize_candidate(
    raw: dict[str, Any],
    *,
    media_type: str = "movie",
    relationship_type: str,
    relationship_label: str,
    explanation: str,
    score: float,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    tid = raw.get("tmdb_id") or raw.get("id")
    if not isinstance(tid, int) or isinstance(tid, bool) or tid <= 0:
        return None
    title = str(raw.get("title") or raw.get("name") or "").strip()
    if not title:
        return None
    release_date = str(raw.get("release_date") or raw.get("first_air_date") or "").strip()
    vote_avg = raw.get("vote_average")
    vote_num = float(vote_avg) if isinstance(vote_avg, (int, float)) else 0.0
    out: dict[str, Any] = {
        "id": tid,
        "tmdb_id": tid,
        "media_type": media_type,
        "title": title,
        "poster_path": raw.get("poster_path"),
        "backdrop_path": raw.get("backdrop_path"),
        "release_date": release_date,
        "release_year": raw.get("release_year") or _safe_year(release_date),
        "status": raw.get("status"),
        "vote_average": round(vote_num, 1) if vote_num > 0 else raw.get("vote_average"),
        "popularity": raw.get("popularity"),
        "original_language": raw.get("original_language"),
        "genres": raw.get("genres") or [],
        "genre_ids": raw.get("genre_ids") or [g["id"] for g in (raw.get("genres") or []) if isinstance(g, dict) and g.get("id")],
        "relationship_type": relationship_type,
        "relationship_label": relationship_label,
        "explanation": explanation,
        "secondary_relationships": [],
        "_score": float(score),
    }
    if extra:
        out.update(extra)
    return out


def _load_target_feature_and_details(
    tmdb_id: int,
    media_type: str,
    *,
    language: str = "en-US",
) -> tuple[dict[str, Any], dict[str, Any]]:
    details: dict[str, Any] = {}
    try:
        details = (
            tmdb_service.get_tv_details(
                tmdb_id,
                language=language,
                append_to_response="credits,keywords,similar,recommendations",
            )
            if media_type == "tv"
            else tmdb_service.get_movie_details(
                tmdb_id,
                language=language,
                append_to_response="credits,keywords,similar,recommendations",
            )
        )
    except AppError as exc:
        logger.warning(
            "TMDB details unavailable for relationship lookup",
            extra={"tmdb_id": tmdb_id, "media_type": media_type, "error_type": type(exc).__name__},
        )

    feature = None
    if details and details.get("id"):
        feature = movie_feature_service.extract_features_from_tmdb_payload(details, media_type)
        try:
            upsert_movie_feature(tmdb_id, media_type, feature_data=feature)
        except Exception:
            pass
    else:
        feature = get_movie_feature(tmdb_id, media_type) or {}

    return feature or {}, details or {}


def _classify_collection_part(
    *,
    target_title: str,
    target_year: int | None,
    part: dict[str, Any],
    idx: int,
    target_idx: int | None,
    total_parts: int,
    collection_name: str,
) -> tuple[str, str, str, float]:
    """Distinguish Direct Prequel, Direct Sequel, Earlier Franchise Entry, and Later Franchise Entry."""
    part_title = str(part.get("title") or part.get("name") or "").strip()
    part_year = _safe_year(part.get("release_date"))
    cname = collection_name or "this franchise"

    if target_idx is None:
        return ("same_franchise", "Same Franchise", f"Part of {cname}.", 90.0)

    if idx == target_idx + 1:
        year_gap = (part_year - target_year) if (part_year and target_year) else None
        is_distant_reboot = year_gap is not None and year_gap >= 6 and not _DIRECT_SEQUEL_TITLE_HINTS.search(part_title)
        if is_distant_reboot:
            return (
                "same_franchise",
                "Later Franchise Entry",
                f"Later entry in {cname} ({part_year}).",
                91.0,
            )
        return (
            "direct_sequel",
            "Direct Sequel",
            f"Direct sequel to {target_title} in {cname}.",
            100.0,
        )

    if idx == target_idx - 1:
        year_gap = (target_year - part_year) if (part_year and target_year) else None
        is_direct_pair = (
            total_parts <= 3
            or bool(_DIRECT_SEQUEL_TITLE_HINTS.search(target_title))
            or (year_gap is not None and year_gap <= 2)
        )
        if is_direct_pair:
            is_explicit_prequel = "prequel" in part_title.lower()
            return (
                "prequel",
                "Prequel" if is_explicit_prequel else "Earlier Installment",
                (
                    f"Narrative prequel to {target_title} in {cname}."
                    if is_explicit_prequel
                    else f"Direct predecessor to {target_title} in {cname}."
                ),
                98.0,
            )
        return (
            "same_franchise",
            "Earlier Franchise Entry",
            f"Earlier franchise entry in {cname}.",
            92.0,
        )

    if idx < target_idx:
        return (
            "same_franchise",
            "Earlier Franchise Entry",
            f"Earlier franchise entry in {cname}.",
            88.0,
        )

    return (
        "same_franchise",
        "Later Franchise Entry",
        f"Later franchise entry in {cname}.",
        89.0,
    )


def _run_in_app_context(app_obj: Any, fn: Any, *args: Any, **kwargs: Any) -> Any:
    if app_obj is not None:
        with app_obj.app_context():
            return fn(*args, **kwargs)
    return fn(*args, **kwargs)


def _prefetch_tmdb_dependencies(
    *,
    mtype: str,
    collection_id: int | None,
    sibling_collection_ids: list[int],
    person_ids: list[int],
    target_genres: set[int],
    target_lang: str,
    language: str,
) -> dict[str, Any]:
    """Fetch independent TMDB collections, person credits, and discovery results concurrently."""
    app_obj = current_app._get_current_object() if has_app_context() else None
    results: dict[str, Any] = {
        "collections": {},
        "persons": {},
        "discover": None,
    }
    tasks: list[tuple[str, Any, Any, tuple[Any, ...], dict[str, Any]]] = []

    if mtype == "movie" and collection_id:
        tasks.append(("collection", collection_id, tmdb_service.get_collection_details, (collection_id,), {"language": language}))
    for scid in sibling_collection_ids[:2]:
        tasks.append(("collection", scid, tmdb_service.get_collection_details, (scid,), {"language": language}))
    for pid in person_ids:
        tasks.append(("person", pid, tmdb_service.get_person_details, (pid,), {"language": language}))
    if mtype == "movie" and target_genres and target_lang:
        today_iso = datetime.now(timezone.utc).date().isoformat()
        tasks.append((
            "discover",
            "lang",
            tmdb_service.discover_movies,
            (),
            {
                "genre_ids": sorted(target_genres)[:2],
                "with_original_language": target_lang,
                "sort_by": "vote_average.desc" if target_lang != "en" else "popularity.desc",
                "primary_release_date_lte": today_iso,
                "vote_average_gte": 6.4,
                "page": 1,
            },
        ))
    elif mtype == "tv" and target_genres and target_lang:
        tasks.append((
            "discover",
            "lang",
            tmdb_service.discover_tv,
            (),
            {
                "genre_ids": sorted(target_genres)[:2],
                "with_original_language": target_lang,
                "sort_by": "vote_average.desc" if target_lang != "en" else "popularity.desc",
                "vote_average_gte": 6.4,
                "page": 1,
            },
        ))

    if not tasks:
        return results

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(tasks))) as executor:
        future_map = {
            executor.submit(_run_in_app_context, app_obj, fn, *args, **kwargs): (kind, key)
            for kind, key, fn, args, kwargs in tasks
        }
        done, _ = concurrent.futures.wait(future_map.keys(), timeout=8.0)
        for fut in done:
            kind, key = future_map[fut]
            try:
                val = fut.result()
                if kind == "collection":
                    results["collections"][key] = val
                elif kind == "person":
                    results["persons"][key] = val
                elif kind == "discover":
                    results["discover"] = val
            except Exception:
                pass

    return results


def _apply_user_state_to_feed(
    base_result: dict[str, Any],
    *,
    excluded_keys: set[tuple[str, int]],
    watched_keys: set[tuple[str, int]],
    watchlist_keys: set[tuple[str, int]],
) -> dict[str, Any]:
    """Overlay release eligibility, user exclusions, watched, and watchlist flags onto a cached base feed."""
    filtered_items: list[dict[str, Any]] = []
    for item in base_result.get("items") or []:
        if not is_title_released(item):
            continue
        key = (item.get("media_type", "movie"), int(item["tmdb_id"]))
        if key in excluded_keys:
            continue
        cloned = dict(item)
        cloned["is_watched"] = key in watched_keys
        cloned["in_watchlist"] = key in watchlist_keys
        filtered_items.append(cloned)

    filtered_sections: list[dict[str, Any]] = []
    for sec in base_result.get("sections") or []:
        sec_items: list[dict[str, Any]] = []
        for item in sec.get("items") or []:
            if not is_title_released(item):
                continue
            key = (item.get("media_type", "movie"), int(item["tmdb_id"]))
            if key in excluded_keys:
                continue
            cloned = dict(item)
            cloned["is_watched"] = key in watched_keys
            cloned["in_watchlist"] = key in watchlist_keys
            sec_items.append(cloned)
        if sec_items:
            filtered_sections.append({**sec, "items": sec_items, "count": len(sec_items)})

    filtered_related: list[dict[str, Any]] = []
    for item in base_result.get("related_content") or []:
        if not is_title_released(item):
            continue
        key = (item.get("media_type", "movie"), int(item["tmdb_id"]))
        if key in excluded_keys:
            continue
        cloned = dict(item)
        cloned["is_watched"] = key in watched_keys
        cloned["in_watchlist"] = key in watchlist_keys
        filtered_related.append(cloned)

    return {
        "target": dict(base_result.get("target") or {}),
        "items": filtered_items,
        "related_content": filtered_related,
        "sections": filtered_sections,
        "total_items": len(filtered_items),
    }


def get_intelligent_similar_movies(
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    user_id: Any = None,
    language: str = "en-US",
    per_section_limit: int = 8,
    use_cache: bool | None = None,
) -> dict[str, Any]:
    """Build a unified, strictly prioritized, deduplicated recommendation feed for a Movie/TV page."""
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    cache_enabled = (not current_app.testing if has_app_context() else False) if use_cache is None else bool(use_cache)

    excluded_keys: set[tuple[str, int]] = {(mtype, tid)}
    watched_keys: set[tuple[str, int]] = set()
    watchlist_keys: set[tuple[str, int]] = set()
    if user_id is not None:
        try:
            fb_map = recommendation_feedback_service.get_feedback_map(user_id)
            for k, fb in fb_map.items():
                if fb.get("feedback_type") in {"not_interested", "dislike", "hide"}:
                    excluded_keys.add(k)
        except Exception:
            pass
        try:
            states = list_user_movie_states(user_id, limit=200)
            for st in states:
                k = (st.get("media_type", "movie"), int(st["tmdb_id"]))
                if st.get("watched"):
                    watched_keys.add(k)
                if st.get("in_watchlist"):
                    watchlist_keys.add(k)
        except Exception:
            pass

    cache_ver = "v3" if mtype == "tv" else "v2"
    result_cache_key = f"rel:unified:{cache_ver}:{mtype}:{tid}:{language}:{per_section_limit}"
    current_local_count = 0
    if cache_enabled:
        try:
            current_local_count = int(mongo.get_db()[MOVIE_FEATURES_COLLECTION].count_documents({}))
            cached_doc = get_cached_response(result_cache_key)
            if cached_doc and isinstance(cached_doc.get("response_data"), dict):
                cached_payload = cached_doc["response_data"]
                if cached_payload.get("local_count") == current_local_count:
                    return _apply_user_state_to_feed(
                        cached_payload,
                        excluded_keys=excluded_keys,
                        watched_keys=watched_keys,
                        watchlist_keys=watchlist_keys,
                    )
        except Exception:
            pass

    target_feature, details = _load_target_feature_and_details(tid, mtype, language=language)
    target_title = target_feature.get("title") or details.get("title") or details.get("name") or f"TMDB #{tid}"
    target_year = target_feature.get("release_year") or _safe_year(target_feature.get("release_date"))
    collection = target_feature.get("belongs_to_collection")
    collection_id = collection.get("id") if isinstance(collection, dict) else None
    collection_name = collection.get("name") if isinstance(collection, dict) else ""

    universes = _find_universes_for_item(tid, collection_id)
    priority_sibling_cols: list[int] = []
    for u in universes:
        for scid in u.get("priority_sibling_collections", []):
            if scid != collection_id and scid not in priority_sibling_cols:
                priority_sibling_cols.append(scid)

    target_directors = {d["id"]: d["name"] for d in (target_feature.get("directors") or []) if d.get("id")}
    target_cast_list = [c for c in (target_feature.get("cast") or [])[:8] if c.get("id")]
    target_cast_by_id: dict[int, dict[str, Any]] = {}
    for idx, c in enumerate(target_cast_list):
        c_order = int(c["order"]) if isinstance(c.get("order"), int) else idx
        target_cast_by_id[c["id"]] = {
            "id": c["id"],
            "name": c["name"],
            "order": c_order,
            "character": c.get("character") or "",
            "aliases": _extract_character_aliases(c.get("character")),
        }

    target_themes = set(target_feature.get("themes") or [])
    target_patterns = set(target_feature.get("storytelling_patterns") or [])
    target_genres = {g["id"] for g in (target_feature.get("genres") or []) if g.get("id")}
    target_lang = str(target_feature.get("original_language") or "").strip().lower()
    tv_source = analyze_tv_source_identity(target_feature, details) if mtype == "tv" else None

    dedup_person_ids = list(dict.fromkeys([
        *list(target_directors.keys())[:3],
        *list(target_cast_by_id.keys())[:5],
    ]))
    prefetched = _prefetch_tmdb_dependencies(
        mtype=mtype,
        collection_id=collection_id,
        sibling_collection_ids=priority_sibling_cols,
        person_ids=dedup_person_ids,
        target_genres=target_genres,
        target_lang=target_lang,
        language=language,
    )

    placed: dict[tuple[str, int], dict[str, Any]] = {}

    def _register(cand: dict[str, Any] | None) -> None:
        if not cand:
            return
        key = (cand["media_type"], int(cand["tmdb_id"]))
        if key == (mtype, tid):
            return
        existing = placed.get(key)
        if existing is None:
            placed[key] = cand
            return

        new_prio = SECTION_META[cand["relationship_type"]]["priority"]
        old_prio = SECTION_META[existing["relationship_type"]]["priority"]
        if new_prio < old_prio:
            merged_sec = [
                *existing["secondary_relationships"],
                existing["relationship_label"],
            ]
            cand["secondary_relationships"] = list(dict.fromkeys(
                r for r in merged_sec if r and r != cand["relationship_label"]
            ))[:3]
            placed[key] = cand
        elif new_prio == old_prio and cand["_score"] > existing["_score"]:
            merged_sec = [
                *existing["secondary_relationships"],
                existing["relationship_label"],
            ]
            cand["secondary_relationships"] = list(dict.fromkeys(
                r for r in merged_sec if r and r != cand["relationship_label"]
            ))[:3]
            placed[key] = cand
        else:
            if (
                cand["relationship_label"]
                and cand["relationship_label"] != existing["relationship_label"]
                and cand["relationship_label"] not in existing["secondary_relationships"]
            ):
                existing["secondary_relationships"] = (
                    existing["secondary_relationships"] + [cand["relationship_label"]]
                )[:3]

    # 1 & 2 & 3a: Official Collection Prequels, Sequels, and Franchise Entries
    if mtype == "movie" and collection_id:
        col_data = prefetched["collections"].get(collection_id)
        if col_data:
            parts = [p for p in (col_data.get("parts") or []) if isinstance(p, dict) and p.get("id")]
            parts.sort(key=lambda p: (str(p.get("release_date") or "9999-12-31"), int(p["id"])))
            target_idx = next((i for i, p in enumerate(parts) if int(p["id"]) == tid), None)
            for idx, part in enumerate(parts):
                if int(part["id"]) == tid:
                    continue
                rel_type, rel_label, expl, score = _classify_collection_part(
                    target_title=target_title,
                    target_year=target_year,
                    part=part,
                    idx=idx,
                    target_idx=target_idx,
                    total_parts=len(parts),
                    collection_name=collection_name or str(col_data.get("name") or ""),
                )
                _register(
                    _normalize_candidate(
                        part,
                        media_type="movie",
                        relationship_type=rel_type,
                        relationship_label=rel_label,
                        explanation=expl,
                        score=score,
                    )
                )

    # 3b: Connected Cinematic Universes (keeping separate continuities distinct)
    local_features = list_movie_features(limit=200)
    if universes:
        uni_collection_ids: set[int] = set()
        uni_bridge_ids: set[int] = set()
        uni_names = [u["name"] for u in universes]
        for u in universes:
            uni_collection_ids.update(u.get("collection_ids", set()))
            uni_bridge_ids.update(u.get("bridge_tmdb_ids", set()))
            uni_bridge_ids.update(u.get("crossover_tmdb_ids", set()))

        for feat in local_features:
            fid = feat.get("tmdb_id")
            if not fid or fid == tid or feat.get("media_type") != "movie":
                continue
            fcol = (feat.get("belongs_to_collection") or {}).get("id")
            if (fcol and fcol in uni_collection_ids and fcol != collection_id) or (fid in uni_bridge_ids):
                _register(
                    _normalize_candidate(
                        feat,
                        media_type="movie",
                        relationship_type="same_universe",
                        relationship_label="Same Universe",
                        explanation=f"Connected entry in the {uni_names[0]}.",
                        score=86.0 + min(4.0, float(feat.get("vote_average") or 0.0) * 0.4),
                    )
                )

        # Use prefetched sibling collections in the same universe
        for scid in priority_sibling_cols[:2]:
            scol = prefetched["collections"].get(scid)
            if not scol:
                continue
            scol_name = scol.get("name") or uni_names[0]
            for part in (scol.get("parts") or [])[:4]:
                if not isinstance(part, dict) or not part.get("id"):
                    continue
                _register(
                    _normalize_candidate(
                        part,
                        media_type="movie",
                        relationship_type="same_universe",
                        relationship_label="Same Universe",
                        explanation=f"Connected {uni_names[0]} entry ({scol_name}).",
                        score=84.0 + min(4.0, float(part.get("vote_average") or 0.0) * 0.4),
                    )
                )

    # 6. Same Director (support ALL directors, strictly validated directing credits)
    director_matches: dict[tuple[str, int], dict[str, Any]] = {}
    for did, dname in list(target_directors.items())[:3]:
        person_data = prefetched["persons"].get(did) or {}
        crew_credits = (person_data.get("combined_credits") or {}).get("crew") or []
        for entry in crew_credits:
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            job = str(entry.get("job") or "").strip().lower()
            dept = str(entry.get("department") or "").strip().lower()
            if job != "director" or (dept and dept != "directing"):
                continue
            emtype = "tv" if entry.get("media_type") == "tv" else "movie"
            # Do not treat single-episode TV directing credits as movie director equivalents
            if mtype == "movie" and emtype == "tv":
                continue
            # Filter out unverified/micro-short noise when vote_count is explicitly tiny
            v_cnt = entry.get("vote_count")
            pop = float(entry.get("popularity") or 0.0)
            if isinstance(v_cnt, int) and v_cnt < 10 and pop < 3.0:
                continue
            key = (emtype, int(entry["id"]))
            bucket = director_matches.setdefault(
                key,
                {"raw": entry, "media_type": emtype, "directors": []},
            )
            if dname not in bucket["directors"]:
                bucket["directors"].append(dname)

    for feat in local_features:
        fmtype = feat.get("media_type", "movie")
        fid = feat.get("tmdb_id")
        if not fid or (fmtype, fid) == (mtype, tid):
            continue
        if mtype == "movie" and fmtype == "tv":
            continue
        f_dirs = {d["id"]: d["name"] for d in (feat.get("directors") or []) if d.get("id")}
        shared_dir_ids = [did for did in target_directors if did in f_dirs]
        if shared_dir_ids:
            key = (fmtype, int(fid))
            bucket = director_matches.setdefault(
                key,
                {"raw": feat, "media_type": fmtype, "directors": []},
            )
            for did in shared_dir_ids:
                dname = target_directors[did]
                if dname not in bucket["directors"]:
                    bucket["directors"].append(dname)

    for info in director_matches.values():
        dnames = info["directors"]
        dir_label = " & ".join(dnames)
        raw = info["raw"]
        if tv_source is not None and info["media_type"] == "tv":
            eligible, tv_score, _, _ = evaluate_and_score_tv_candidate(
                tv_source,
                raw,
                relationship_hint="same_director",
                shared_creator_names=dnames,
            )
            if not eligible:
                continue
        v_avg = float(raw.get("vote_average") or 0.0)
        _register(
            _normalize_candidate(
                raw,
                media_type=info["media_type"],
                relationship_type="same_director",
                relationship_label="Same Director",
                explanation=f"Directed by {dir_label}.",
                score=tv_score if (tv_source is not None and info["media_type"] == "tv") else (72.0 + len(dnames) * 4.0 + min(8.0, v_avg)),
                extra={"matched_directors": dnames},
            )
        )

    # 4 & 7: Related Characters + Combined Cast Similarity (from prefetched person credits & local_features)
    cast_aggregates: dict[tuple[str, int], dict[str, Any]] = {}
    for aid, t_actor in list(target_cast_by_id.items())[:5]:
        person_data = prefetched["persons"].get(aid) or {}
        cast_credits = (person_data.get("combined_credits") or {}).get("cast") or []
        for entry in cast_credits:
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            emtype = "tv" if entry.get("media_type") == "tv" else "movie"
            if mtype == "movie" and emtype == "tv":
                continue
            eid = int(entry["id"])
            if (emtype, eid) == (mtype, tid):
                continue

            # Check fictional character continuity first
            matched_char = _character_match(t_actor["aliases"], entry.get("character"))
            if matched_char:
                if tv_source is not None and emtype == "tv":
                    eligible_char, _, _, _ = evaluate_and_score_tv_candidate(
                        tv_source,
                        entry,
                        relationship_hint="related_characters",
                        has_character_match=True,
                    )
                    if not eligible_char:
                        continue
                _register(
                    _normalize_candidate(
                        entry,
                        media_type=emtype,
                        relationship_type="related_characters",
                        relationship_label="Shared Character",
                        explanation=f"Features {t_actor['name']} as {matched_char}.",
                        score=82.0 + min(8.0, float(entry.get("vote_average") or 0.0)),
                        extra={"matched_character": matched_char},
                    )
                )

            # Aggregate for Combined Cast Similarity
            key = (emtype, eid)
            agg = cast_aggregates.setdefault(
                key,
                {"raw": entry, "media_type": emtype, "actors": {}},
            )
            if aid not in agg["actors"]:
                agg["actors"][aid] = {
                    "name": t_actor["name"],
                    "target_order": t_actor["order"],
                    "cand_order": int(entry["order"]) if isinstance(entry.get("order"), int) else 99,
                }

    # Also enrich cast & character matches from local_features
    for feat in local_features:
        fmtype = feat.get("media_type", "movie")
        fid = feat.get("tmdb_id")
        if not fid or (fmtype, fid) == (mtype, tid):
            continue
        if mtype == "movie" and fmtype == "tv":
            continue
        f_cast = [c for c in (feat.get("cast") or [])[:8] if c.get("id")]
        for c_idx, fc in enumerate(f_cast):
            aid = fc["id"]
            if aid not in target_cast_by_id:
                continue
            t_actor = target_cast_by_id[aid]
            matched_char = _character_match(t_actor["aliases"], fc.get("character"))
            if matched_char:
                _register(
                    _normalize_candidate(
                        feat,
                        media_type=fmtype,
                        relationship_type="related_characters",
                        relationship_label="Shared Character",
                        explanation=f"Features {t_actor['name']} as {matched_char}.",
                        score=83.0 + min(8.0, float(feat.get("vote_average") or 0.0)),
                        extra={"matched_character": matched_char},
                    )
                )
            key = (fmtype, int(fid))
            agg = cast_aggregates.setdefault(
                key,
                {"raw": feat, "media_type": fmtype, "actors": {}},
            )
            if aid not in agg["actors"]:
                agg["actors"][aid] = {
                    "name": t_actor["name"],
                    "target_order": t_actor["order"],
                    "cand_order": int(fc["order"]) if isinstance(fc.get("order"), int) else c_idx,
                }

    # Score Combined Cast Similarity (multiple shared leads > single lead; drop weak single minor cast)
    for agg in cast_aggregates.values():
        actors_info = sorted(agg["actors"].values(), key=lambda a: a["target_order"])
        shared_count = len(actors_info)
        if shared_count == 0:
            continue
        lead_matches = [a for a in actors_info if a["target_order"] <= 2]
        if shared_count == 1 and not lead_matches:
            continue

        raw = agg["raw"]
        if tv_source is not None and agg["media_type"] == "tv":
            eligible, tv_score, tv_label, tv_expl = evaluate_and_score_tv_candidate(
                tv_source,
                raw,
                relationship_hint="combined_cast",
                shared_cast_count=shared_count,
            )
            if not eligible:
                continue
            _register(
                _normalize_candidate(
                    raw,
                    media_type="tv",
                    relationship_type="combined_cast",
                    relationship_label=tv_label,
                    explanation=tv_expl,
                    score=tv_score,
                    extra={"shared_cast_count": shared_count},
                )
            )
            continue
        v_cnt = raw.get("vote_count")
        pop = float(raw.get("popularity") or 0.0)
        if shared_count == 1 and isinstance(v_cnt, int) and v_cnt < 20 and pop < 5.0:
            continue

        weight_sum = sum(
            3.0 if a["target_order"] <= 2 else (2.0 if a["target_order"] <= 5 else 1.0)
            for a in actors_info
        )
        synergy_bonus = (shared_count - 1) * 6.0
        v_avg = float(raw.get("vote_average") or 0.0)
        score = 50.0 + weight_sum + synergy_bonus + min(4.0, v_avg * 0.4)

        names_preview = ", ".join(a["name"] for a in actors_info[:3])
        if shared_count >= 2:
            rel_label = f"{shared_count} Shared Cast"
            if len(lead_matches) >= 2:
                expl = f"Reunites {shared_count} shared cast members including leads {names_preview}."
            else:
                expl = f"Features {shared_count} shared cast members: {names_preview}."
        else:
            rel_label = "Shared Lead Cast"
            expl = f"Stars lead actor {actors_info[0]['name']} from {target_title}."

        _register(
            _normalize_candidate(
                raw,
                media_type=agg["media_type"],
                relationship_type="combined_cast",
                relationship_label=rel_label,
                explanation=expl,
                score=score,
                extra={"shared_cast_count": shared_count},
            )
        )

    # 7. Same Language (intelligently filtered by shared genre/themes, never generic sequel-pattern overlap)
    _structural_patterns = {"sequel_franchise", "remake", "reboot", "anthology"}
    lang_name = _LANGUAGE_NAMES.get(target_lang, target_lang.upper() if target_lang else "")
    for feat in local_features:
        fmtype = feat.get("media_type", "movie")
        fid = feat.get("tmdb_id")
        if not fid or (fmtype, fid) == (mtype, tid):
            continue
        f_lang = str(feat.get("original_language") or "").strip().lower()
        if not target_lang or f_lang != target_lang:
            continue
        f_genres = {g["id"] for g in (feat.get("genres") or []) if g.get("id")}
        shared_genres = target_genres & f_genres
        f_themes = set(feat.get("themes") or []) - _structural_patterns
        f_patterns = set(feat.get("storytelling_patterns") or []) - _structural_patterns
        clean_target_themes = target_themes - _structural_patterns
        clean_target_patterns = target_patterns - _structural_patterns
        shared_themes = (clean_target_themes & f_themes) | (clean_target_patterns & f_patterns)

        if target_lang == "en":
            if len(shared_genres) < 2 and not (shared_genres and shared_themes):
                continue
        else:
            if not shared_genres and not shared_themes:
                continue

        shared_genre_names = [
            _TMDB_GENRE_NAMES[gid]
            for gid in sorted(shared_genres)
            if gid in _TMDB_GENRE_NAMES
        ]
        top_genre_name = shared_genre_names[0] if shared_genre_names else ""
        badge = f"{lang_name} · {top_genre_name}" if top_genre_name else f"{lang_name} Cinema"
        genre_phrase = (
            " & ".join(g.lower() for g in shared_genre_names[:2])
            if shared_genre_names
            else "cinema"
        )
        theme_label = next(iter(sorted(shared_themes)), "").replace("_", " ")
        if theme_label:
            expl = f"{lang_name} {genre_phrase} sharing {theme_label} themes with {target_title}."
        else:
            expl = f"{lang_name} {genre_phrase} with similar tone and scale."
        v_avg = float(feat.get("vote_average") or 0.0)
        score = 62.0 + len(shared_genres) * 3.5 + len(shared_themes) * 4.0 + min(5.0, v_avg * 0.5)
        _register(
            _normalize_candidate(
                feat,
                media_type=fmtype,
                relationship_type="same_language",
                relationship_label=badge,
                explanation=expl,
                score=score,
            )
        )

    if target_genres and target_lang:
        disc = prefetched.get("discover")
        for row in (disc or {}).get("results") or []:
            if not isinstance(row, dict):
                continue
            if str(row.get("original_language") or "").strip().lower() != target_lang:
                continue
            r_genres = set(row.get("genre_ids") or [])
            shared_g = target_genres & r_genres
            if target_lang == "en" and len(shared_g) < 2:
                continue
            if not shared_g:
                continue
            top_gid = next(iter(sorted(shared_g)))
            top_gname = _TMDB_GENRE_NAMES.get(top_gid, "")
            badge = f"{lang_name} · {top_gname}" if top_gname else f"{lang_name} Cinema"
            v_avg = float(row.get("vote_average") or 0.0)
            if tv_source is not None:
                eligible, tv_score, tv_label, tv_expl = evaluate_and_score_tv_candidate(
                    tv_source,
                    row,
                    relationship_hint="discover",
                )
                if not eligible:
                    continue
                _register(
                    _normalize_candidate(
                        row,
                        media_type="tv",
                        relationship_type="same_language",
                        relationship_label=badge,
                        explanation=tv_expl,
                        score=tv_score,
                    )
                )
                continue
            _register(
                _normalize_candidate(
                    row,
                    media_type=mtype,
                    relationship_type="same_language",
                    relationship_label=badge,
                    explanation=f"{lang_name} {top_gname.lower() or ('series' if mtype == 'tv' else 'film')} sharing genre and style with {target_title}.",
                    score=60.0 + len(shared_g) * 3.0 + min(6.0, v_avg * 0.6),
                )
            )

    if mtype == "tv" and tv_source is not None:
        tv_pools = list((details.get("recommendations") or {}).get("results") or []) + list(
            (details.get("similar") or {}).get("results") or []
        )
        for row in tv_pools:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            eligible, tv_score, tv_label, tv_expl = evaluate_and_score_tv_candidate(
                tv_source,
                row,
                relationship_hint="similar",
            )
            if not eligible:
                continue
            _register(
                _normalize_candidate(
                    row,
                    media_type="tv",
                    relationship_type="same_language",
                    relationship_label=tv_label,
                    explanation=tv_expl,
                    score=tv_score,
                )
            )

    # Build unified feed ordered strictly by priority (1..7), then category-specific relevance
    buckets: dict[str, list[dict[str, Any]]] = {}
    for cand in placed.values():
        buckets.setdefault(cand["relationship_type"], []).append(cand)

    unified_items: list[dict[str, Any]] = []
    related_content: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []

    ordered_keys = sorted(SECTION_META.keys(), key=lambda k: SECTION_META[k]["priority"])
    for key in ordered_keys:
        items = buckets.get(key) or []
        if not items:
            continue
        if key == "prequel":
            items.sort(key=lambda x: (-x["_score"], str(x.get("release_date") or "0000-01-01")), reverse=False)
        elif key in {"direct_sequel", "same_franchise"}:
            items.sort(key=lambda x: (-x["_score"], str(x.get("release_date") or "9999-12-31")))
        else:
            items.sort(key=lambda x: (-x["_score"], -float(x.get("vote_average") or 0.0), int(x["tmdb_id"])))

        trimmed = [{k: v for k, v in item.items() if k != "_score"} for item in items[:per_section_limit]]
        same_media_items = [item for item in trimmed if item.get("media_type") == mtype]
        cross_media_items = [item for item in trimmed if item.get("media_type") != mtype]
        unified_items.extend(same_media_items)
        related_content.extend(cross_media_items)
        if same_media_items:
            meta = SECTION_META[key]
            sections.append(
                {
                    "key": key,
                    "title": meta["title"],
                    "subtitle": meta["subtitle"],
                    "items": same_media_items,
                    "count": len(same_media_items),
                }
            )

    base_result = {
        "target": {
            "tmdb_id": tid,
            "media_type": mtype,
            "title": target_title,
            "original_language": target_lang,
            "directors": list(target_directors.values()),
            "collection": collection,
            "universes": [{"key": u["key"], "name": u["name"]} for u in universes],
        },
        "items": unified_items,
        "related_content": related_content,
        "sections": sections,
        "total_items": len(unified_items),
    }

    if cache_enabled and unified_items:
        try:
            updated_local_count = int(mongo.get_db()[MOVIE_FEATURES_COLLECTION].count_documents({}))
            upsert_cache_entry(
                cache_key=result_cache_key,
                endpoint="relationship:unified",
                query_params={"tmdb_id": tid, "media_type": mtype, "language": language, "limit": per_section_limit},
                response_data={**base_result, "local_count": updated_local_count},
                ttl_seconds=3600,
            )
        except Exception:
            pass

    return _apply_user_state_to_feed(
        base_result,
        excluded_keys=excluded_keys,
        watched_keys=watched_keys,
        watchlist_keys=watchlist_keys,
    )
