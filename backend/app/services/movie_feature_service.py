"""Persistent movie and TV feature extraction service using TMDB and MongoDB."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from app.models.movie_feature_model import (
    get_movie_feature,
    get_movie_features_batch,
    upsert_movie_feature,
)
from app.models.user_model import utc_now
from app.services import tmdb_service
from app.utils.errors import AppError, NotFoundError, ValidationError
from app.utils.validators import validate_media_type, validate_tmdb_id

logger = logging.getLogger(__name__)

DEFAULT_FEATURE_TTL_SECONDS: int = 7 * 24 * 3600  # 7 days freshness window

_KEY_CREW_JOBS: frozenset[str] = frozenset(
    {
        "Director",
        "Writer",
        "Screenplay",
        "Story",
        "Creator",
        "Producer",
        "Executive Producer",
        "Original Music Composer",
        "Composer",
        "Director of Photography",
    }
)

# Curated, evidence-backed keyword/genre -> theme mappings
_THEME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "time_travel": ("time travel", "time loop", "temporal", "alternate timeline"),
    "psychological": ("psychological", "mind", "hallucination", "memory loss", "amnesia", "identity"),
    "dystopia": ("dystopia", "dystopian", "post-apocalyptic", "totalitarian", "cyberpunk"),
    "survival": ("survival", "stranded", "wilderness", "disaster", "apocalypse"),
    "revenge": ("revenge", "vengeance", "retribution"),
    "coming_of_age": ("coming of age", "teenage", "high school", "adolescence", "growing up"),
    "heist": ("heist", "robbery", "con artist", "caper"),
    "space_exploration": ("space", "astronaut", "galaxy", "alien", "spacecraft", "mars"),
    "artificial_intelligence": ("artificial intelligence", "robot", "android", "cyborg", "ai"),
    "superhero": ("superhero", "superpower", "vigilante", "comic book"),
    "family_dynamics": ("family", "father", "mother", "sibling", "parenthood", "marriage"),
    "friendship": ("friendship", "buddy", "camaraderie", "brotherhood"),
    "crime_underworld": ("mafia", "gangster", "cartel", "organized crime", "detective", "murder"),
    "war_conflict": ("war", "soldier", "battlefield", "military", "world war"),
    "biographical": ("biography", "biopic", "true story", "historical figure"),
    "sports": ("sports", "boxing", "football", "basketball", "olympics", "coach"),
}

_PATTERN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "based_on_true_story": ("based on true story", "true story", "true crime", "real life"),
    "based_on_book": ("based on novel", "based on book", "based on comic", "literary adaptation"),
    "non_linear": ("non linear", "nonlinear", "flashback", "multiple timelines"),
    "plot_twist": ("twist ending", "surprise ending", "unreliable narrator"),
    "anthology": ("anthology", "episodic"),
    "ensemble_cast": ("ensemble", "multiple storylines", "interconnected"),
    "found_footage": ("found footage", "mockumentary"),
    "sequel_franchise": ("sequel", "remake", "reboot", "spin off", "spinoff"),
}

_GENRE_TO_TONE: dict[str, tuple[str, ...]] = {
    "horror": ("dark", "tense"),
    "thriller": ("suspenseful", "tense"),
    "mystery": ("suspenseful", "intriguing"),
    "comedy": ("humorous", "lighthearted"),
    "romance": ("romantic", "heartfelt"),
    "drama": ("emotional", "character_driven"),
    "action": ("intense", "fast_paced"),
    "adventure": ("adventurous", "epic"),
    "fantasy": ("imaginative", "epic"),
    "science fiction": ("cerebral", "futuristic"),
    "animation": ("imaginative",),
    "family": ("heartfelt", "wholesome"),
    "documentary": ("informative", "grounded"),
    "crime": ("gritty", "tense"),
    "war": ("gritty", "intense"),
    "history": ("grounded", "epic"),
    "music": ("uplifting", "emotional"),
}

_TONE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "dark": ("dark", "noir", "bleak", "grim"),
    "satirical": ("satire", "parody", "dark comedy", "black comedy"),
    "inspirational": ("inspiring", "underdog", "triumph"),
    "melancholic": ("grief", "tragedy", "loss", "melancholy"),
    "whimsical": ("whimsical", "quirky", "fairy tale"),
    "gritty": ("gritty", "brutal", "raw"),
}


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned


def _extract_release_year(raw_date: Any) -> int | None:
    if not isinstance(raw_date, str):
        return None
    prefix = raw_date.strip()[:4]
    if len(prefix) == 4 and prefix.isdigit():
        year = int(prefix)
        if 1888 <= year <= 2100:
            return year
    return None


def _extract_runtime(payload: dict[str, Any], media_type: str) -> int | None:
    if media_type == "movie":
        rt = payload.get("runtime")
        if isinstance(rt, int) and not isinstance(rt, bool) and rt > 0:
            return rt
        return None
    ep_rt = payload.get("episode_run_time")
    if isinstance(ep_rt, list):
        for val in ep_rt:
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                return val
    rt = payload.get("runtime")
    if isinstance(rt, int) and not isinstance(rt, bool) and rt > 0:
        return rt
    return None


def _extract_keywords(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_kw_block = payload.get("keywords")
    raw_items: list[Any] = []
    if isinstance(raw_kw_block, dict):
        # TMDB uses 'keywords' for movies and 'results' for TV series
        if isinstance(raw_kw_block.get("keywords"), list):
            raw_items = raw_kw_block["keywords"]
        elif isinstance(raw_kw_block.get("results"), list):
            raw_items = raw_kw_block["results"]
    elif isinstance(raw_kw_block, list):
        raw_items = raw_kw_block

    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        cleaned_name = name.strip()
        key = cleaned_name.lower()
        if key in seen:
            continue
        seen.add(key)
        kid = item.get("id")
        entry: dict[str, Any] = {"name": cleaned_name}
        if isinstance(kid, int) and not isinstance(kid, bool) and kid > 0:
            entry["id"] = kid
        normalized.append(entry)
    return normalized


def _extract_people(
    payload: dict[str, Any],
    media_type: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    credits = payload.get("credits")
    if not isinstance(credits, dict):
        credits = {}

    cast_out: list[dict[str, Any]] = []
    seen_cast: set[int] = set()
    raw_cast = credits.get("cast")
    if isinstance(raw_cast, list):
        sorted_cast = sorted(
            (c for c in raw_cast if isinstance(c, dict)),
            key=lambda c: c.get("order") if isinstance(c.get("order"), int) else 9999,
        )
        for member in sorted_cast[:15]:
            pid = member.get("id")
            name = member.get("name")
            if (
                not isinstance(pid, int)
                or isinstance(pid, bool)
                or pid <= 0
                or not isinstance(name, str)
                or not name.strip()
                or pid in seen_cast
            ):
                continue
            seen_cast.add(pid)
            cast_out.append(
                {
                    "id": pid,
                    "name": name.strip(),
                    "character": str(member.get("character") or "").strip(),
                    "order": int(member.get("order")) if isinstance(member.get("order"), int) else len(cast_out),
                }
            )

    directors_out: list[dict[str, Any]] = []
    seen_directors: set[str] = set()
    crew_out: list[dict[str, Any]] = []
    seen_crew: set[tuple[int, str]] = set()

    if media_type == "tv" and isinstance(payload.get("created_by"), list):
        for creator in payload["created_by"]:
            if not isinstance(creator, dict):
                continue
            cid = creator.get("id")
            cname = creator.get("name")
            if isinstance(cid, int) and not isinstance(cid, bool) and cid > 0 and isinstance(cname, str) and cname.strip():
                d_key = f"id:{cid}"
                if d_key not in seen_directors:
                    seen_directors.add(d_key)
                    directors_out.append({"id": cid, "name": cname.strip()})
                if (cid, "Creator") not in seen_crew:
                    seen_crew.add((cid, "Creator"))
                    crew_out.append(
                        {"id": cid, "name": cname.strip(), "job": "Creator", "department": "Writing"}
                    )

    raw_crew = credits.get("crew")
    if isinstance(raw_crew, list):
        for member in raw_crew:
            if not isinstance(member, dict):
                continue
            pid = member.get("id")
            name = member.get("name")
            job = str(member.get("job") or "").strip()
            if (
                not isinstance(pid, int)
                or isinstance(pid, bool)
                or pid <= 0
                or not isinstance(name, str)
                or not name.strip()
            ):
                continue
            cleaned_name = name.strip()
            if job == "Director":
                d_key = f"id:{pid}"
                if d_key not in seen_directors:
                    seen_directors.add(d_key)
                    directors_out.append({"id": pid, "name": cleaned_name})
            if job in _KEY_CREW_JOBS and len(crew_out) < 25:
                if (pid, job) not in seen_crew:
                    seen_crew.add((pid, job))
                    crew_out.append(
                        {
                            "id": pid,
                            "name": cleaned_name,
                            "job": job,
                            "department": str(member.get("department") or "").strip(),
                        }
                    )

    return cast_out, directors_out, crew_out


def _derive_semantic_features(
    *,
    genres: list[dict[str, Any]],
    keyword_names: list[str],
    overview: str,
) -> tuple[list[str], list[str], list[str]]:
    """Derive reliable themes, storytelling patterns, and tone from TMDB genres, keywords, and overview."""
    kw_blob = " | ".join(k.lower() for k in keyword_names)
    overview_lower = overview.lower()
    combined_blob = f"{kw_blob} | {overview_lower}"

    themes: list[str] = []
    for theme_key, triggers in _THEME_KEYWORDS.items():
        if any(tok in combined_blob for tok in triggers):
            themes.append(theme_key)

    patterns: list[str] = []
    for pattern_key, triggers in _PATTERN_KEYWORDS.items():
        if any(tok in combined_blob for tok in triggers):
            patterns.append(pattern_key)

    tone_set: list[str] = []
    seen_tones: set[str] = set()
    for g in genres:
        g_name = str(g.get("name") or "").strip().lower()
        for t in _GENRE_TO_TONE.get(g_name, ()):
            if t not in seen_tones:
                seen_tones.add(t)
                tone_set.append(t)
    for tone_key, triggers in _TONE_KEYWORDS.items():
        if any(tok in combined_blob for tok in triggers) and tone_key not in seen_tones:
            seen_tones.add(tone_key)
            tone_set.append(tone_key)

    return themes, patterns, tone_set


def extract_features_from_tmdb_payload(
    payload: dict[str, Any],
    media_type: str,
    *,
    ttl_seconds: int = DEFAULT_FEATURE_TTL_SECONDS,
) -> dict[str, Any]:
    """Normalize a raw TMDB movie/TV details payload into structured recommendation features."""
    if not isinstance(payload, dict) or not payload.get("id"):
        raise ValidationError(errors={"payload": "Invalid TMDB details payload."})

    mtype = validate_media_type(media_type, "media_type")
    tid = validate_tmdb_id(payload.get("id"), "tmdb_id")

    title = str(
        (payload.get("title") or payload.get("original_title") or "")
        if mtype == "movie"
        else (payload.get("name") or payload.get("original_name") or "")
    ).strip()
    original_title = str(
        (payload.get("original_title") or payload.get("title") or "")
        if mtype == "movie"
        else (payload.get("original_name") or payload.get("name") or "")
    ).strip()
    overview = str(payload.get("overview") or "").strip()
    tagline = str(payload.get("tagline") or "").strip()

    release_date_raw = payload.get("release_date") if mtype == "movie" else payload.get("first_air_date")
    release_date = release_date_raw.strip() if isinstance(release_date_raw, str) and release_date_raw.strip() else None
    release_year = _extract_release_year(release_date)
    runtime_minutes = _extract_runtime(payload, mtype)

    orig_lang = payload.get("original_language")
    original_language = (
        orig_lang.strip().lower() if isinstance(orig_lang, str) and orig_lang.strip() else None
    )

    spoken_languages: list[str] = []
    if isinstance(payload.get("spoken_languages"), list):
        for lang in payload["spoken_languages"]:
            if isinstance(lang, dict) and isinstance(lang.get("iso_639_1"), str) and lang["iso_639_1"].strip():
                code = lang["iso_639_1"].strip().lower()
                if code not in spoken_languages:
                    spoken_languages.append(code)

    origin_countries: list[str] = []
    raw_countries = payload.get("origin_country") or payload.get("production_countries")
    if isinstance(raw_countries, list):
        for item in raw_countries:
            code = item if isinstance(item, str) else (item.get("iso_3166_1") if isinstance(item, dict) else None)
            if isinstance(code, str) and code.strip():
                up = code.strip().upper()
                if up not in origin_countries:
                    origin_countries.append(up)

    genres: list[dict[str, Any]] = []
    genre_ids: list[int] = []
    if isinstance(payload.get("genres"), list):
        for g in payload["genres"]:
            if not isinstance(g, dict):
                continue
            gid = g.get("id")
            gname = g.get("name")
            if isinstance(gid, int) and not isinstance(gid, bool) and gid > 0 and isinstance(gname, str) and gname.strip():
                genres.append({"id": gid, "name": gname.strip()})
                if gid not in genre_ids:
                    genre_ids.append(gid)

    keywords = _extract_keywords(payload)
    keyword_names = [k["name"] for k in keywords]
    cast, directors, crew = _extract_people(payload, mtype)
    writers = [
        {"id": c["id"], "name": c["name"], "job": c["job"]}
        for c in crew
        if c.get("job") in {"Writer", "Screenplay", "Story", "Creator"}
    ]

    raw_collection = payload.get("belongs_to_collection")
    belongs_to_collection: dict[str, Any] | None = None
    if isinstance(raw_collection, dict) and isinstance(raw_collection.get("id"), int) and raw_collection["id"] > 0:
        belongs_to_collection = {
            "id": int(raw_collection["id"]),
            "name": str(raw_collection.get("name") or "").strip(),
            "poster_path": raw_collection.get("poster_path"),
            "backdrop_path": raw_collection.get("backdrop_path"),
        }

    production_companies: list[dict[str, Any]] = []
    seen_companies: set[int] = set()
    if isinstance(payload.get("production_companies"), list):
        for comp in payload["production_companies"]:
            if not isinstance(comp, dict):
                continue
            cid = comp.get("id")
            cname = str(comp.get("name") or "").strip()
            if isinstance(cid, int) and not isinstance(cid, bool) and cid > 0 and cname and cid not in seen_companies:
                seen_companies.add(cid)
                production_companies.append({"id": cid, "name": cname})
                if len(production_companies) >= 6:
                    break

    themes, patterns, tone = _derive_semantic_features(
        genres=genres,
        keyword_names=keyword_names,
        overview=overview,
    )

    normalized_tags: list[str] = []
    seen_tags: set[str] = set()

    def _add_tag(tag: str) -> None:
        if tag and tag not in seen_tags:
            seen_tags.add(tag)
            normalized_tags.append(tag)

    for g in genres:
        _add_tag(f"genre:{_slugify(g['name'])}")
    if belongs_to_collection:
        _add_tag(f"collection:{belongs_to_collection['id']}")
    for comp in production_companies:
        _add_tag(f"company:{comp['id']}")
    for kname in keyword_names:
        slug = _slugify(kname)
        if slug:
            _add_tag(f"kw:{slug}")
    for th in themes:
        _add_tag(f"theme:{th}")
    for pat in patterns:
        _add_tag(f"pattern:{pat}")
    for tn in tone:
        _add_tag(f"tone:{tn}")
    for d in directors:
        if "id" in d:
            _add_tag(f"person:{d['id']}")
    for c in cast[:5]:
        _add_tag(f"person:{c['id']}")
    if original_language:
        _add_tag(f"lang:{original_language}")
    if release_year is not None:
        decade = (release_year // 10) * 10
        _add_tag(f"decade:{decade}s")

    poster = payload.get("poster_path")
    backdrop = payload.get("backdrop_path")
    popularity = float(payload["popularity"]) if isinstance(payload.get("popularity"), (int, float)) else None
    vote_avg = float(payload["vote_average"]) if isinstance(payload.get("vote_average"), (int, float)) else None
    vote_cnt = int(payload["vote_count"]) if isinstance(payload.get("vote_count"), int) and not isinstance(payload.get("vote_count"), bool) else None

    now = utc_now()
    return {
        "tmdb_id": tid,
        "media_type": mtype,
        "title": title,
        "original_title": original_title,
        "overview": overview,
        "tagline": tagline,
        "poster_path": poster.strip() if isinstance(poster, str) and poster.strip() else None,
        "backdrop_path": backdrop.strip() if isinstance(backdrop, str) and backdrop.strip() else None,
        "release_date": release_date,
        "release_year": release_year,
        "runtime_minutes": runtime_minutes,
        "original_language": original_language,
        "spoken_languages": spoken_languages,
        "origin_countries": origin_countries,
        "popularity": popularity,
        "vote_average": vote_avg,
        "vote_count": vote_cnt,
        "genres": genres,
        "genre_ids": genre_ids,
        "keywords": keywords,
        "keyword_names": keyword_names,
        "cast": cast,
        "directors": directors,
        "writers": writers,
        "crew": crew,
        "belongs_to_collection": belongs_to_collection,
        "production_companies": production_companies,
        "themes": themes,
        "storytelling_patterns": patterns,
        "tone": tone,
        "normalized_tags": normalized_tags,
        "source": "tmdb",
        "extracted_at": now,
        "expires_at": now + timedelta(seconds=max(60, int(ttl_seconds))),
    }


def extract_and_store_features(
    tmdb_id: Any,
    media_type: Any = "movie",
    *,
    force_refresh: bool = False,
    language: str = "en-US",
    ttl_seconds: int = DEFAULT_FEATURE_TTL_SECONDS,
) -> dict[str, Any]:
    """
    Retrieve persisted movie/TV features from MongoDB, or extract via TMDB and persist them.

    Prevents duplicate records using (media_type, tmdb_id) and falls back to stale persisted
    features if TMDB is temporarily unavailable.
    """
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")

    existing = get_movie_feature(tid, mtype)
    now = utc_now()
    if (
        not force_refresh
        and existing is not None
        and existing.get("expires_at") is not None
        and existing["expires_at"] > now
    ):
        return {**existing, "cache_status": "persisted"}

    try:
        raw_details = (
            tmdb_service.get_movie_details(
                tid,
                language=language,
                append_to_response=["credits", "keywords"],
            )
            if mtype == "movie"
            else tmdb_service.get_tv_details(
                tid,
                language=language,
                append_to_response=["credits", "keywords"],
            )
        )
    except NotFoundError:
        raise
    except AppError as exc:
        if existing is not None:
            logger.warning(
                "TMDB unavailable during feature refresh; returning stale persisted feature",
                extra={"tmdb_id": tid, "media_type": mtype, "error_code": exc.code},
            )
            return {**existing, "cache_status": "stale_fallback"}
        raise

    extracted = extract_features_from_tmdb_payload(
        raw_details,
        mtype,
        ttl_seconds=ttl_seconds,
    )
    stored = upsert_movie_feature(tid, mtype, feature_data=extracted)
    return {**stored, "cache_status": "extracted"}


def get_stored_features(tmdb_id: Any, media_type: Any = "movie") -> dict[str, Any] | None:
    """Read persisted features from MongoDB without calling TMDB."""
    return get_movie_feature(tmdb_id, media_type)


def extract_features_batch(
    items: list[tuple[Any, Any]],
    *,
    force_refresh: bool = False,
    language: str = "en-US",
) -> dict[str, Any]:
    """Extract and store features for multiple (tmdb_id, media_type) pairs safely."""
    succeeded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for raw_id, raw_type in items:
        try:
            feature = extract_and_store_features(
                raw_id,
                raw_type,
                force_refresh=force_refresh,
                language=language,
            )
            succeeded.append(feature)
        except AppError as exc:
            failed.append(
                {
                    "tmdb_id": raw_id,
                    "media_type": raw_type,
                    "error_code": exc.code,
                    "message": exc.message,
                }
            )

    return {
        "succeeded": succeeded,
        "failed": failed,
        "succeeded_count": len(succeeded),
        "failed_count": len(failed),
    }


def load_features_for_items(items: list[tuple[int, str]]) -> dict[tuple[int, str], dict[str, Any]]:
    """Batch-load persisted features from MongoDB for recommendation scoring."""
    return get_movie_features_batch(items)
