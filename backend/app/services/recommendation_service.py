"""Deterministic, explainable content-based recommendation engine (Phase 3, Step 3.3)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import date, datetime, timezone
import logging
import math
import re
import threading
from typing import Any

from flask import current_app, has_app_context

from app.models.movie_cache_model import get_cached_response, upsert_cache_entry
from app.models.movie_feature_model import list_movie_features
from app.models.user_movie_state_model import list_user_movie_states
from app.services import (
    collaborative_service,
    movie_feature_service,
    preference_service,
    recommendation_feedback_service,
    tmdb_service,
)
from app.services.recommendation_ranking import (
    diversify_and_rank_candidates,
    resolve_ranking_config,
)
from app.utils.errors import AppError, ValidationError
from app.utils.release_eligibility import is_title_released
from app.utils.validators import (
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
)

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_ALLOWED_MEDIA_FILTERS = frozenset({"all", "movie", "tv"})
_BUCKET_ORDER = (
    "genres",
    "directors",
    "themes",
    "patterns",
    "tones",
    "actors",
    "keywords",
    "languages",
    "decades",
)


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("_", value.strip().lower()).strip("_")


def _coerce_user_object_id(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _get_scoring_weights() -> dict[str, float]:
    cfg = current_app.config
    return {
        "genres": float(cfg.get("REC_WEIGHT_GENRES", 2.5)),
        "themes": float(cfg.get("REC_WEIGHT_THEMES", 2.0)),
        "keywords": float(cfg.get("REC_WEIGHT_KEYWORDS", 1.2)),
        "patterns": float(cfg.get("REC_WEIGHT_PATTERNS", 1.5)),
        "tones": float(cfg.get("REC_WEIGHT_TONES", 1.4)),
        "directors": float(cfg.get("REC_WEIGHT_DIRECTORS", 2.2)),
        "actors": float(cfg.get("REC_WEIGHT_ACTORS", 1.4)),
        "languages": float(cfg.get("REC_WEIGHT_LANGUAGE", 1.0)),
        "decades": float(cfg.get("REC_WEIGHT_DECADE", 0.9)),
        "popularity_prior": float(cfg.get("REC_WEIGHT_POPULARITY_PRIOR", 0.25)),
        "confidence_floor": float(cfg.get("REC_CONFIDENCE_FLOOR", 0.35)),
    }


def _extract_candidate_buckets(
    feature: dict[str, Any],
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, str]]:
    """Extract deduplicated feature tags per bucket and human-readable labels.

    Returns:
        buckets: mapping of bucket_name -> list of (canonical_key, display_label)
            where directors/actors use a single canonical person key to prevent
            double-counting `person:<id>` and `director:<slug>` / `actor:<slug>`.
        tag_aliases: mapping of secondary tag -> primary canonical key when needed.
    """
    buckets: dict[str, dict[str, str]] = {name: {} for name in _BUCKET_ORDER}
    person_aliases: dict[str, str] = {}

    # Genres
    for genre in feature.get("genres") or []:
        if isinstance(genre, dict) and genre.get("name"):
            name = str(genre["name"]).strip()
            slug = _slugify(name)
            if slug:
                buckets["genres"][f"genre:{slug}"] = name
        elif isinstance(genre, str) and genre.strip():
            name = genre.strip()
            slug = _slugify(name)
            if slug:
                buckets["genres"][f"genre:{slug}"] = name

    # Themes
    for theme in feature.get("themes") or []:
        if isinstance(theme, str) and theme.strip():
            slug = _slugify(theme)
            if slug:
                buckets["themes"][f"theme:{slug}"] = theme.replace("_", " ").strip()

    # Keywords
    for kw in feature.get("keyword_names") or []:
        if isinstance(kw, str) and kw.strip():
            slug = _slugify(kw)
            if slug:
                buckets["keywords"][f"kw:{slug}"] = kw.strip()
    for kw in feature.get("keywords") or []:
        if isinstance(kw, dict) and kw.get("name"):
            name = str(kw["name"]).strip()
            slug = _slugify(name)
            if slug and f"kw:{slug}" not in buckets["keywords"]:
                buckets["keywords"][f"kw:{slug}"] = name

    # Storytelling patterns
    for pattern in feature.get("storytelling_patterns") or []:
        if isinstance(pattern, str) and pattern.strip():
            slug = _slugify(pattern)
            if slug:
                buckets["patterns"][f"pattern:{slug}"] = pattern.replace("_", " ").strip()

    # Tones
    for tone in feature.get("tone") or []:
        if isinstance(tone, str) and tone.strip():
            slug = _slugify(tone)
            if slug:
                buckets["tones"][f"tone:{slug}"] = tone.replace("_", " ").strip()

    # Directors (track seen person IDs so actors don't double-count the same person)
    seen_people: set[str] = set()
    for director in feature.get("directors") or []:
        if not isinstance(director, dict):
            continue
        name = str(director.get("name") or "").strip()
        pid = director.get("id")
        slug = _slugify(name) if name else ""
        if pid is not None and str(pid).isdigit():
            canonical = f"person:{int(pid)}"
            buckets["directors"][canonical] = name or f"Director #{pid}"
            seen_people.add(canonical)
            if slug:
                person_aliases[canonical] = f"director:{slug}"
        elif slug:
            canonical = f"director:{slug}"
            buckets["directors"][canonical] = name
            seen_people.add(canonical)

    # Actors (top 8 billed cast)
    for actor in (feature.get("cast") or [])[:8]:
        if not isinstance(actor, dict):
            continue
        name = str(actor.get("name") or "").strip()
        pid = actor.get("id")
        slug = _slugify(name) if name else ""
        if pid is not None and str(pid).isdigit():
            canonical = f"person:{int(pid)}"
            if canonical in seen_people:
                continue
            buckets["actors"][canonical] = name or f"Actor #{pid}"
            seen_people.add(canonical)
            if slug:
                person_aliases[canonical] = f"actor:{slug}"
        elif slug:
            canonical = f"actor:{slug}"
            if canonical in seen_people:
                continue
            buckets["actors"][canonical] = name
            seen_people.add(canonical)

    # Language
    lang = feature.get("original_language")
    if isinstance(lang, str) and lang.strip():
        code = lang.strip().lower()
        buckets["languages"][f"lang:{code}"] = code.upper()

    # Decade
    year = feature.get("release_year")
    if isinstance(year, int) and not isinstance(year, bool) and 1880 <= year <= 2100:
        decade = f"{(year // 10) * 10}s"
        buckets["decades"][f"decade:{decade}"] = decade

    # Backfill from normalized_tags without duplicating already-captured tags
    for tag in feature.get("normalized_tags") or []:
        if not isinstance(tag, str) or ":" not in tag:
            continue
        prefix, val = tag.split(":", 1)
        val = val.strip()
        if not val:
            continue
        if prefix == "genre" and tag not in buckets["genres"]:
            buckets["genres"][tag] = val.replace("_", " ").title()
        elif prefix == "theme" and tag not in buckets["themes"]:
            buckets["themes"][tag] = val.replace("_", " ")
        elif prefix == "kw" and tag not in buckets["keywords"]:
            buckets["keywords"][tag] = val.replace("_", " ")
        elif prefix == "pattern" and tag not in buckets["patterns"]:
            buckets["patterns"][tag] = val.replace("_", " ")
        elif prefix == "tone" and tag not in buckets["tones"]:
            buckets["tones"][tag] = val.replace("_", " ")
        elif prefix == "person" and tag not in seen_people:
            buckets["actors"][tag] = f"Person #{val}"
            seen_people.add(tag)
        elif prefix == "lang" and tag not in buckets["languages"]:
            buckets["languages"][tag] = val.upper()
        elif prefix == "decade" and tag not in buckets["decades"]:
            buckets["decades"][tag] = val

    return {name: list(entries.items()) for name, entries in buckets.items()}, person_aliases


def _compute_quality_prior(feature: dict[str, Any]) -> float:
    popularity = feature.get("popularity")
    vote_average = feature.get("vote_average")

    pop_score = 0.0
    if isinstance(popularity, (int, float)) and not isinstance(popularity, bool) and popularity > 0:
        pop_score = min(1.0, math.log1p(float(popularity)) / math.log1p(500.0))

    rating_score = 0.0
    if isinstance(vote_average, (int, float)) and not isinstance(vote_average, bool) and vote_average > 0:
        rating_score = min(1.0, max(0.0, float(vote_average) / 10.0))

    if pop_score > 0 and rating_score > 0:
        return round(0.55 * pop_score + 0.45 * rating_score, 6)
    return round(max(pop_score, rating_score), 6)


def _format_reason_phrase(bucket: str, label: str) -> str:
    if bucket == "directors":
        return f"{label} films"
    if bucket == "actors":
        return f"performances by {label}"
    if bucket == "themes":
        return f"{label} themes"
    if bucket == "tones":
        return f"{label} tone"
    if bucket == "patterns":
        return f"{label} storytelling"
    if bucket == "decades":
        return f"{label} cinema"
    if bucket == "languages":
        return f"{label} language titles"
    return label


def _build_explanation(
    *,
    matched_reasons: list[dict[str, Any]],
    fallback_used: bool,
    already_watched: bool,
) -> str:
    positive_reasons = [r for r in matched_reasons if r["contribution"] > 0]
    if not positive_reasons:
        if already_watched:
            return "Popular title from your watch history."
        if fallback_used:
            return "Popular trending title on CineMate while we learn your taste profile."
        return "Recommended based on overall catalog popularity."

    top = positive_reasons[:3]
    phrases = [_format_reason_phrase(r["dimension"], r["label"]) for r in top]
    if len(phrases) == 1:
        joined = phrases[0]
    elif len(phrases) == 2:
        joined = f"{phrases[0]} and {phrases[1]}"
    else:
        joined = f"{phrases[0]}, {phrases[1]}, and {phrases[2]}"

    prefix = "Worth a rewatch because you enjoy" if already_watched else "Recommended because you enjoy"
    return f"{prefix} {joined}."


def _score_candidate(
    feature: dict[str, Any],
    *,
    combined_vector: dict[str, Any],
    weights: dict[str, float],
    already_watched: bool,
    watch_count: int,
    fallback_used: bool,
) -> dict[str, Any]:
    combined_scores: dict[str, float] = combined_vector.get("combined_tag_scores") or {}
    buckets, person_aliases = _extract_candidate_buckets(feature)

    has_explicit = bool(combined_vector.get("has_explicit_preferences"))
    has_behavioural = bool(combined_vector.get("has_behavioural_profile"))
    beh_confidence = float(
        (combined_vector.get("behavioural_profile_summary") or {}).get("confidence", 0.0)
    )
    eff_explicit = float((combined_vector.get("weights") or {}).get("effective_explicit_weight", 0.0))
    eff_behavioural = float(
        (combined_vector.get("weights") or {}).get("effective_behavioural_weight", 0.0)
    )

    floor = max(0.1, min(1.0, weights["confidence_floor"]))
    beh_scale = floor + (1.0 - floor) * max(0.0, min(1.0, beh_confidence))
    if has_explicit and has_behavioural:
        confidence_multiplier = eff_explicit * 1.0 + eff_behavioural * beh_scale
    elif has_explicit:
        confidence_multiplier = 1.0
    elif has_behavioural:
        confidence_multiplier = beh_scale
    else:
        confidence_multiplier = 0.0

    dimension_scores: dict[str, float] = {}
    matched_reasons: list[dict[str, Any]] = []
    content_score = 0.0

    for bucket_name in _BUCKET_ORDER:
        entries = buckets[bucket_name]
        if not entries or not combined_scores:
            dimension_scores[bucket_name] = 0.0
            continue

        bucket_weight = weights[bucket_name]
        norm_factor = math.sqrt(len(entries))
        raw_sum = 0.0

        for canonical_key, label in entries:
            tag_score = combined_scores.get(canonical_key)
            if tag_score is None and canonical_key in person_aliases:
                tag_score = combined_scores.get(person_aliases[canonical_key])
            if tag_score is None or tag_score == 0.0:
                continue

            contribution = (float(tag_score) * bucket_weight * confidence_multiplier) / norm_factor
            raw_sum += contribution
            matched_reasons.append(
                {
                    "dimension": bucket_name,
                    "tag": canonical_key,
                    "label": label,
                    "contribution": round(contribution, 4),
                }
            )

        dimension_scores[bucket_name] = round(raw_sum, 4)
        content_score += raw_sum

    quality_prior = _compute_quality_prior(feature)
    prior_component = weights["popularity_prior"] * quality_prior
    total_score = round(content_score + prior_component, 4)

    matched_reasons.sort(key=lambda item: (-abs(item["contribution"]), item["dimension"], item["label"]))
    explanation = _build_explanation(
        matched_reasons=matched_reasons,
        fallback_used=fallback_used,
        already_watched=already_watched,
    )

    return {
        "tmdb_id": feature["tmdb_id"],
        "media_type": feature["media_type"],
        "title": feature.get("title") or "",
        "original_title": feature.get("original_title") or "",
        "overview": feature.get("overview") or "",
        "poster_path": feature.get("poster_path"),
        "backdrop_path": feature.get("backdrop_path"),
        "release_date": feature.get("release_date"),
        "release_year": feature.get("release_year"),
        "original_language": feature.get("original_language"),
        "genres": list(feature.get("genres") or []),
        "popularity": feature.get("popularity") or 0.0,
        "vote_average": feature.get("vote_average") or 0.0,
        "score": total_score,
        "content_score": round(content_score, 4),
        "quality_prior": round(prior_component, 4),
        "quality_unit": quality_prior,
        "already_watched": already_watched,
        "watch_count": watch_count,
        "explanation": explanation,
        "reasons": matched_reasons[:5],
        "dimension_scores": dimension_scores,
    }


def _matches_filters(
    feature: dict[str, Any],
    *,
    genre: str | None,
    min_year: int | None,
    max_year: int | None,
    language: str | None,
    exclude_ids: set[tuple[str, int]],
) -> bool:
    key = (feature["media_type"], int(feature["tmdb_id"]))
    if key in exclude_ids:
        return False

    year = feature.get("release_year")
    if min_year is not None and (not isinstance(year, int) or year < min_year):
        return False
    if max_year is not None and (not isinstance(year, int) or year > max_year):
        return False

    if language is not None:
        feat_lang = (feature.get("original_language") or "").strip().lower()
        if feat_lang != language:
            return False

    if genre is not None:
        target = genre.strip().lower()
        matched_genre = False
        for g in feature.get("genres") or []:
            if isinstance(g, dict):
                if str(g.get("id", "")).lower() == target or _slugify(str(g.get("name", ""))) == _slugify(target):
                    matched_genre = True
                    break
            elif isinstance(g, str) and _slugify(g) == _slugify(target):
                matched_genre = True
                break
        if not matched_genre:
            return False

    return True


def _load_candidate_features(
    *,
    media_type: str,
    pool_limit: int,
    allow_tmdb_fallback: bool,
) -> list[dict[str, Any]]:
    if media_type == "all":
        half_limit = max(12, pool_limit // 2)
        movie_cands = list_movie_features(media_type="movie", limit=half_limit, skip=0)
        tv_cands = list_movie_features(media_type="tv", limit=half_limit, skip=0)
        candidates = movie_cands + tv_cands
    elif media_type == "tv":
        movie_cands = []
        tv_cands = list_movie_features(media_type="tv", limit=pool_limit, skip=0)
        candidates = list(tv_cands)
    else:
        movie_cands = list_movie_features(media_type="movie", limit=pool_limit, skip=0)
        tv_cands = []
        candidates = list(movie_cands)

    existing_keys = {(f["media_type"], int(f["tmdb_id"])) for f in candidates}
    need_movie_backfill = media_type in {"all", "movie"} and len(movie_cands) < 12
    need_tv_backfill = media_type in {"all", "tv"} and len(tv_cands) < 12

    if (need_movie_backfill or need_tv_backfill) and allow_tmdb_fallback and current_app.config.get("TMDB_ACCESS_TOKEN"):
        raw_pool: list[dict[str, Any]] = []
        if need_tv_backfill:
            try:
                tv_trending = tmdb_service.get_trending(media_type="tv", time_window="week", page=1)
                for t_item in tv_trending.get("results") or []:
                    raw_pool.append({"media_type": "tv", **t_item})
            except AppError as exc:
                logger.warning("TMDB TV trending backfill skipped", extra={"error_code": getattr(exc, "code", "TMDB_ERROR")})
            try:
                tv_popular = tmdb_service.get_popular_tv(page=1)
                for t_item in tv_popular.get("results") or []:
                    raw_pool.append({"media_type": "tv", **t_item})
            except AppError as exc:
                logger.warning("TMDB TV popular backfill skipped", extra={"error_code": getattr(exc, "code", "TMDB_ERROR")})

        if need_movie_backfill:
            try:
                mv_trending = tmdb_service.get_trending(media_type="movie", time_window="week", page=1)
                for m_item in mv_trending.get("results") or []:
                    raw_pool.append({"media_type": "movie", **m_item})
            except AppError as exc:
                logger.warning("TMDB movie trending backfill skipped", extra={"error_code": getattr(exc, "code", "TMDB_ERROR")})
            try:
                mv_popular = tmdb_service.get_popular_movies(page=1)
                for p_item in mv_popular.get("results") or []:
                    raw_pool.append({"media_type": "movie", **p_item})
            except AppError as exc:
                logger.warning("TMDB movie popular backfill skipped", extra={"error_code": getattr(exc, "code", "TMDB_ERROR")})

        new_movie_extractions = 0
        new_tv_extractions = 0
        for item in raw_pool:
            tid = item.get("id")
            mtype = item.get("media_type") or ("tv" if media_type == "tv" else "movie")
            if not tid or mtype not in {"movie", "tv"}:
                continue
            if mtype == "movie" and new_movie_extractions >= 12:
                continue
            if mtype == "tv" and new_tv_extractions >= 12:
                continue
            if (mtype, int(tid)) in existing_keys:
                continue
            try:
                extracted = movie_feature_service.extract_and_store_features(tid, mtype)
                candidates.append(extracted)
                existing_keys.add((mtype, int(tid)))
                if mtype == "tv":
                    new_tv_extractions += 1
                else:
                    new_movie_extractions += 1
            except AppError:
                continue

    deduped: dict[tuple[str, int], dict[str, Any]] = {}
    for feature in candidates:
        if not is_title_released(feature):
            continue
        key = (feature["media_type"], int(feature["tmdb_id"]))
        if key not in deduped:
            deduped[key] = feature
    return list(deduped.values())


def get_recommendations(
    user_id: Any,
    *,
    media_type: str = "all",
    include_watched: bool = False,
    rewatch_only: bool = False,
    genre: str | None = None,
    min_year: int | None = None,
    max_year: int | None = None,
    language: str | None = None,
    exclude_tmdb_ids: list[int] | None = None,
    explicit_weight: float | None = None,
    behavioural_weight: float | None = None,
    diversity_strength: float | None = None,
    novelty_strength: float | None = None,
    page: int = 1,
    limit: int = 20,
    allow_tmdb_fallback: bool = True,
) -> dict[str, Any]:
    """Generate deterministic, explainable content-based recommendations for a user."""
    oid = _coerce_user_object_id(user_id)

    normalized_media = (media_type or "all").strip().lower()
    if normalized_media not in _ALLOWED_MEDIA_FILTERS:
        raise ValidationError(
            message="Validation failed",
            errors={"media_type": "Must be 'all', 'movie', or 'tv'."},
        )

    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    if min_year is not None:
        min_year = int(validate_number_range(min_year, "min_year", min_val=1880, max_val=2100, integer_only=True))
    if max_year is not None:
        max_year = int(validate_number_range(max_year, "max_year", min_val=1880, max_val=2100, integer_only=True))
    if min_year is not None and max_year is not None and min_year > max_year:
        raise ValidationError(
            message="Validation failed",
            errors={"min_year": "min_year cannot exceed max_year."},
        )

    normalized_language = language.strip().lower() if isinstance(language, str) and language.strip() else None

    exclude_pairs: set[tuple[str, int]] = set()
    for tid in exclude_tmdb_ids or []:
        if normalized_media == "all":
            exclude_pairs.add(("movie", int(tid)))
            exclude_pairs.add(("tv", int(tid)))
        else:
            exclude_pairs.add((normalized_media, int(tid)))

    if allow_tmdb_fallback and current_app.config.get("TMDB_ACCESS_TOKEN"):
        # Ensure engaged titles with missing features are extracted before scoring
        from app.services import taste_profile_service

        taste_profile_service.recalculate_taste_profile(oid)

    combined_vector = preference_service.get_combined_taste_vector(
        oid,
        explicit_weight=explicit_weight,
        behavioural_weight=behavioural_weight,
    )
    fallback_used = not bool(combined_vector.get("ready_for_recommendations"))

    # Load user watched states (up to 200 per query page)
    states = list_user_movie_states(
        oid,
        media_type=None if normalized_media == "all" else validate_media_type(normalized_media, "media_type"),
        limit=200,
        skip=0,
    )
    watched_map: dict[tuple[str, int], int] = {
        (state["media_type"], int(state["tmdb_id"])): int(state.get("watch_count", 0))
        for state in states
        if state.get("watched")
    }
    watchlist_keys: set[tuple[str, int]] = {
        (state["media_type"], int(state["tmdb_id"]))
        for state in states
        if state.get("in_watchlist")
    }
    feedback_map = recommendation_feedback_service.get_feedback_map(
        oid,
        media_type=None if normalized_media == "all" else normalized_media,
    )

    pool_limit = int(current_app.config.get("REC_CANDIDATE_POOL_LIMIT", 200))
    candidates = _load_candidate_features(
        media_type=normalized_media,
        pool_limit=pool_limit,
        allow_tmdb_fallback=allow_tmdb_fallback,
    )

    # Identify collections/franchises from user's positively engaged watched titles
    watched_collections: dict[int, str] = {}
    for feat in candidates:
        fkey = (feat["media_type"], int(feat["tmdb_id"]))
        if fkey in watched_map:
            col = feat.get("belongs_to_collection")
            if isinstance(col, dict) and isinstance(col.get("id"), int):
                watched_collections[int(col["id"])] = feat.get("title") or col.get("name") or "this series"

    ranking_config = resolve_ranking_config(
        diversity_strength=diversity_strength,
        novelty_strength=novelty_strength,
    )

    weights = _get_scoring_weights()
    scored_items: list[dict[str, Any]] = []
    features_by_key: dict[tuple[str, int], dict[str, Any]] = {}

    for feature in candidates:
        if not is_title_released(feature):
            continue
        key = (feature["media_type"], int(feature["tmdb_id"]))
        features_by_key[key] = feature
        fb = feedback_map.get(key)
        fb_type = fb["feedback_type"] if fb else None

        if fb_type == "not_interested":
            continue

        already_watched = key in watched_map or fb_type == "already_watched"
        watch_count = watched_map.get(key, 0)

        if rewatch_only and not already_watched:
            continue
        if not include_watched and not rewatch_only and already_watched:
            continue

        if not _matches_filters(
            feature,
            genre=genre,
            min_year=min_year,
            max_year=max_year,
            language=normalized_language,
            exclude_ids=exclude_pairs,
        ):
            continue

        scored = _score_candidate(
            feature,
            combined_vector=combined_vector,
            weights=weights,
            already_watched=already_watched,
            watch_count=watch_count,
            fallback_used=fallback_used,
        )
        scored["in_watchlist"] = key in watchlist_keys
        scored["franchise_continuation"] = False
        col = feature.get("belongs_to_collection")
        if (
            not already_watched
            and isinstance(col, dict)
            and isinstance(col.get("id"), int)
            and int(col["id"]) in watched_collections
        ):
            prior_title = watched_collections[int(col["id"])]
            col_name = col.get("name") or "the same franchise"
            scored["content_score"] = round(float(scored["content_score"]) + 1.25, 4)
            scored["franchise_continuation"] = True
            scored["explanation"] = f"Continuation in {col_name} after {prior_title}."
        elif scored["in_watchlist"] and not already_watched:
            scored["explanation"] = f"{scored.get('explanation', '')} (In your watchlist)".strip()
        if fb_type == "disliked":
            scored["content_score"] = round(float(scored["content_score"]) - 2.5, 4)
            scored["user_feedback"] = "disliked"
        elif fb_type == "liked":
            scored["content_score"] = round(float(scored["content_score"]) + 0.35, 4)
            scored["user_feedback"] = "liked"
        elif fb_type == "already_watched":
            scored["user_feedback"] = "already_watched"
        scored_items.append(scored)

    ranked_items = diversify_and_rank_candidates(
        scored_items,
        features_by_key=features_by_key,
        ranking_config=ranking_config,
        has_taste_signal=not fallback_used,
        media_type_filter=normalized_media,
    )

    total = len(ranked_items)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    end = start + validated_limit
    page_items = ranked_items[start:end]

    return {
        "user_id": str(oid),
        "items": page_items,
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
        "filters": {
            "media_type": normalized_media,
            "include_watched": bool(include_watched or rewatch_only),
            "rewatch_only": bool(rewatch_only),
            "genre": genre,
            "min_year": min_year,
            "max_year": max_year,
            "language": normalized_language,
            "diversity_strength": ranking_config["diversity_strength"],
            "novelty_strength": ranking_config["novelty_weight"],
        },
        "ranking_strategy": ranking_config,
        "fallback_used": fallback_used,
        "profile_summary": {
            "has_explicit_preferences": combined_vector["has_explicit_preferences"],
            "has_behavioural_profile": combined_vector["has_behavioural_profile"],
            "ready_for_recommendations": combined_vector["ready_for_recommendations"],
            "weights": combined_vector["weights"],
            "behavioural_confidence": (combined_vector.get("behavioural_profile_summary") or {}).get(
                "confidence", 0.0
            ),
        },
    }


def _resolve_hybrid_weights(
    *,
    content_weight: float | None,
    collaborative_weight: float | None,
) -> tuple[float, float]:
    cfg = current_app.config
    raw_content = float(cfg.get("HYBRID_CONTENT_WEIGHT", 0.65)) if content_weight is None else content_weight
    raw_collab = float(cfg.get("HYBRID_COLLAB_WEIGHT", 0.35)) if collaborative_weight is None else collaborative_weight

    for name, val in (("content_weight", raw_content), ("collaborative_weight", raw_collab)):
        if (
            isinstance(val, bool)
            or not isinstance(val, (int, float))
            or not math.isfinite(float(val))
            or float(val) < 0.0
        ):
            raise ValidationError(
                message="Validation failed",
                errors={name: "Hybrid weight must be a non-negative finite number."},
            )

    raw_content = float(raw_content)
    raw_collab = float(raw_collab)
    total = raw_content + raw_collab
    if total <= 0.0:
        raise ValidationError(
            message="Validation failed",
            errors={"weights": "At least one hybrid weight must be greater than zero."},
        )
    return round(raw_content / total, 6), round(raw_collab / total, 6)


def get_hybrid_recommendations(
    user_id: Any,
    *,
    media_type: str = "all",
    include_watched: bool = False,
    rewatch_only: bool = False,
    genre: str | None = None,
    min_year: int | None = None,
    max_year: int | None = None,
    language: str | None = None,
    exclude_tmdb_ids: list[int] | None = None,
    explicit_weight: float | None = None,
    behavioural_weight: float | None = None,
    diversity_strength: float | None = None,
    novelty_strength: float | None = None,
    content_weight: float | None = None,
    collaborative_weight: float | None = None,
    page: int = 1,
    limit: int = 20,
    allow_tmdb_fallback: bool = True,
    use_collab_cache: bool = True,
) -> dict[str, Any]:
    """Blend content-based recommendations with collaborative filtering signals."""
    oid = _coerce_user_object_id(user_id)
    w_content, w_collab = _resolve_hybrid_weights(
        content_weight=content_weight,
        collaborative_weight=collaborative_weight,
    )
    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    # Fetch full content-based pool (page=1, limit=50) to blend before paginating
    content_result = get_recommendations(
        oid,
        media_type=media_type,
        include_watched=include_watched,
        rewatch_only=rewatch_only,
        genre=genre,
        min_year=min_year,
        max_year=max_year,
        language=language,
        exclude_tmdb_ids=exclude_tmdb_ids,
        explicit_weight=explicit_weight,
        behavioural_weight=behavioural_weight,
        diversity_strength=diversity_strength,
        novelty_strength=novelty_strength,
        page=1,
        limit=50,
        allow_tmdb_fallback=allow_tmdb_fallback,
    )

    collab_signals = collaborative_service.compute_collaborative_signals(
        oid,
        media_type=media_type,
        use_cache=use_collab_cache,
    )
    collab_candidates = collab_signals.get("candidates") or {}

    if not collab_signals.get("collaborative_ready") or not collab_candidates or w_collab == 0.0:
        all_items = content_result["items"]
        total = len(all_items)
        total_pages = math.ceil(total / validated_limit) if total > 0 else 0
        start = (validated_page - 1) * validated_limit
        return {
            **content_result,
            "items": all_items[start : start + validated_limit],
            "pagination": {
                "page": validated_page,
                "limit": validated_limit,
                "total": total,
                "total_pages": total_pages,
                "has_next": validated_page < total_pages,
                "has_prev": validated_page > 1 and total_pages > 0,
            },
            "hybrid_mode": "content_fallback",
            "collaborative_ready": False,
            "neighbor_count": 0,
            "hybrid_weights": {"content_weight": 1.0, "collaborative_weight": 0.0},
        }

    feedback_map = recommendation_feedback_service.get_feedback_map(
        oid,
        media_type=None if media_type == "all" else media_type,
    )
    watched_keys = collab_signals.get("watched_keys") or set()
    exclude_set = set(exclude_tmdb_ids or [])

    merged_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for item in content_result["items"]:
        if not is_title_released(item):
            continue
        key = (item["media_type"], int(item["tmdb_id"]))
        collab_info = collab_candidates.get(key)
        c_score = float(item.get("score", 0.0))
        cf_score = float(collab_info["collaborative_score"]) if collab_info else 0.0
        supporters = int(collab_info["similar_user_support"]) if collab_info else 0

        hybrid_score = round(w_content * c_score + w_collab * cf_score, 4)
        explanation = item.get("explanation") or ""
        if collab_info and supporters > 0:
            explanation = f"{explanation} Also enjoyed by {supporters} user(s) with similar taste."

        merged_by_key[key] = {
            **item,
            "content_ranking_score": c_score,
            "collaborative_score": cf_score,
            "similar_user_support": supporters,
            "score": hybrid_score,
            "explanation": explanation,
            "hybrid_sources": ["content", "collaborative"] if collab_info else ["content"],
        }

    # Include collaborative-only discoveries that weren't in movie_features yet
    for key, cf_info in collab_candidates.items():
        if key in merged_by_key:
            continue
        mtype, tid = key
        if tid in exclude_set:
            continue
        fb = feedback_map.get(key)
        fb_type = fb["feedback_type"] if fb else None
        if fb_type in {"not_interested", "disliked"}:
            continue
        is_watched = key in watched_keys or fb_type == "already_watched"
        if rewatch_only and not is_watched:
            continue
        if not include_watched and not rewatch_only and is_watched:
            continue

        snap = cf_info.get("snapshot") or {}
        cf_score = float(cf_info["collaborative_score"])
        supporters = int(cf_info["similar_user_support"])
        hybrid_score = round(w_collab * cf_score, 4)
        merged_by_key[key] = {
            "tmdb_id": tid,
            "media_type": mtype,
            "title": snap.get("title") or "",
            "poster_path": snap.get("poster_path"),
            "release_year": snap.get("release_year"),
            "genres": [],
            "popularity": 0.0,
            "vote_average": 0.0,
            "content_ranking_score": 0.0,
            "collaborative_score": cf_score,
            "similar_user_support": supporters,
            "score": hybrid_score,
            "already_watched": is_watched,
            "explanation": f"Enjoyed by {supporters} user(s) with similar taste.",
            "hybrid_sources": ["collaborative"],
        }

    ranked = sorted(
        merged_by_key.values(),
        key=lambda x: (
            -float(x["score"]),
            -float(x.get("popularity") or 0.0),
            x["media_type"],
            int(x["tmdb_id"]),
        ),
    )

    total = len(ranked)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    return {
        **content_result,
        "items": ranked[start : start + validated_limit],
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
        "hybrid_mode": "blended",
        "collaborative_ready": True,
        "neighbor_count": collab_signals["neighbor_count"],
        "hybrid_weights": {"content_weight": w_content, "collaborative_weight": w_collab},
    }


def get_recommendation_explanation(
    user_id: Any,
    tmdb_id: int,
    *,
    media_type: str = "movie",
) -> dict[str, Any]:
    """Return a factual, evidence-grounded explanation for why a title fits a user."""
    from app.models.movie_feature_model import get_movie_feature
    from app.utils.errors import NotFoundError

    oid = _coerce_user_object_id(user_id)
    mtype = validate_media_type(media_type, "media_type")
    feature = get_movie_feature(tmdb_id, mtype)
    if feature is None and current_app.config.get("TMDB_ACCESS_TOKEN"):
        feature = movie_feature_service.extract_and_store_features(tmdb_id, mtype)
    if feature is None:
        raise NotFoundError(
            message="Movie or TV features not found for explanation.",
            code="FEATURES_NOT_FOUND",
        )

    combined_vector = preference_service.get_combined_taste_vector(oid)
    fallback_used = not bool(combined_vector.get("ready_for_recommendations"))
    weights = _get_scoring_weights()
    scored = _score_candidate(
        feature,
        combined_vector=combined_vector,
        weights=weights,
        already_watched=False,
        watch_count=0,
        fallback_used=fallback_used,
    )
    collab_signals = collaborative_service.compute_collaborative_signals(oid, media_type=mtype)
    collab_info = (collab_signals.get("candidates") or {}).get((mtype, int(tmdb_id)))
    supporters = int(collab_info["similar_user_support"]) if collab_info else 0
    explanation = scored["explanation"]
    if supporters > 0:
        explanation = f"{explanation} Also enjoyed by {supporters} user(s) with similar taste."

    return {
        "tmdb_id": int(tmdb_id),
        "media_type": mtype,
        "title": scored["title"],
        "explanation": explanation,
        "reasons": scored["reasons"],
        "dimension_scores": scored["dimension_scores"],
        "similar_user_support": supporters,
        "fallback_used": fallback_used,
    }


_THEATRICAL_MAJOR_GENRES: frozenset[int] = frozenset({878, 28, 12, 14})
_THEATRICAL_WINDOW_DAYS = 60


def _has_verified_theatrical_release(details: dict[str, Any], region: str, today_iso: str) -> bool:
    """Verify TMDB release_dates confirm theatrical (type 2/3) release on or before today, not OTT-only."""
    status_lower = str(details.get("status") or "").strip().lower()
    if status_lower in {"planned", "in production", "rumored", "canceled", "cancelled"}:
        return False
    results = ((details.get("release_dates") or {}).get("results") or [])
    if not results:
        # If TMDB release_dates breakdown is absent, rely on now_playing + release_date <= today.
        return True

    region_entries = [
        r for r in results if str(r.get("iso_3166_1") or "").upper() == region.upper()
    ]
    entries_to_check = region_entries or results

    has_theatrical = False
    has_only_digital = False
    for entry in entries_to_check:
        for rd in entry.get("release_dates") or []:
            rtype = rd.get("type")
            rdate = str(rd.get("release_date") or "")[:10]
            if rtype in {2, 3} and (not rdate or rdate <= today_iso):
                has_theatrical = True
            elif rtype == 4:
                has_only_digital = True

    if has_theatrical:
        return True
    if has_only_digital:
        return False
    return True


_SPOTLIGHT_LOCKS_GUARD = threading.Lock()
_SPOTLIGHT_CACHE_LOCKS: dict[str, threading.Lock] = {}
_SPOTLIGHT_TMDB_FUTURE_TIMEOUT_SECONDS = 15.0


def _get_spotlight_lock(cache_key: str) -> threading.Lock:
    with _SPOTLIGHT_LOCKS_GUARD:
        lock = _SPOTLIGHT_CACHE_LOCKS.get(cache_key)
        if lock is None:
            lock = threading.Lock()
            _SPOTLIGHT_CACHE_LOCKS[cache_key] = lock
        return lock


def _call_in_app_context(app_obj: Any, fn: Any, *args: Any, **kwargs: Any) -> Any:
    if app_obj is not None:
        with app_obj.app_context():
            return fn(*args, **kwargs)
    return fn(*args, **kwargs)


def get_theatrical_spotlight(
    *,
    region: str = "IN",
    language: str = "en-US",
    use_cache: bool | None = None,
) -> dict[str, Any]:
    """Dynamically select major, high-profile movies currently playing in cinemas (prioritising India)."""
    target_region = str(region or "IN").strip().upper() or "IN"
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    cache_enabled = (
        (not current_app.testing if has_app_context() else False)
        if use_cache is None
        else bool(use_cache)
    )
    cache_key = f"catalog:theatrical_spotlight:{target_region}:{today_iso}:{language}"

    if cache_enabled:
        lock = _get_spotlight_lock(cache_key)
        with lock:
            return _build_theatrical_spotlight(
                target_region=target_region,
                today=today,
                today_iso=today_iso,
                language=language,
                cache_enabled=True,
                cache_key=cache_key,
            )

    return _build_theatrical_spotlight(
        target_region=target_region,
        today=today,
        today_iso=today_iso,
        language=language,
        cache_enabled=False,
        cache_key=cache_key,
    )


def _build_theatrical_spotlight(
    *,
    target_region: str,
    today: date,
    today_iso: str,
    language: str,
    cache_enabled: bool,
    cache_key: str,
) -> dict[str, Any]:
    if cache_enabled:
        try:
            cached = get_cached_response(cache_key)
            if cached and isinstance(cached.get("response_data"), dict):
                return cached["response_data"]
        except Exception:
            pass

    app_obj = current_app._get_current_object() if has_app_context() else None

    with ThreadPoolExecutor(max_workers=2) as pool:
        np_future = pool.submit(
            _call_in_app_context,
            app_obj,
            tmdb_service.get_now_playing_movies,
            page=1,
            language=language,
            region=target_region,
        )
        tr_future = pool.submit(
            _call_in_app_context,
            app_obj,
            tmdb_service.get_trending,
            media_type="movie",
            time_window="day",
            page=1,
            language=language,
        )

        try:
            now_playing = np_future.result(timeout=_SPOTLIGHT_TMDB_FUTURE_TIMEOUT_SECONDS)
        except (AppError, FuturesTimeoutError, Exception):
            now_playing = {"results": []}

        try:
            trending = tr_future.result(timeout=_SPOTLIGHT_TMDB_FUTURE_TIMEOUT_SECONDS)
        except (AppError, FuturesTimeoutError, Exception):
            trending = {"results": []}

    trending_ranks: dict[int, int] = {}
    for idx, item in enumerate((trending or {}).get("results") or []):
        if isinstance(item, dict) and item.get("id") and item.get("media_type", "movie") != "tv":
            trending_ranks[int(item["id"])] = idx

    preliminary: list[dict[str, Any]] = []
    for item in (now_playing or {}).get("results") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        if item.get("media_type") == "tv":
            continue
        title = str(item.get("title") or "").strip()
        overview = str(item.get("overview") or "").strip()
        backdrop = item.get("backdrop_path")
        raw_rel = str(item.get("release_date") or "").strip()[:10]
        if not title or not overview or not backdrop or not raw_rel:
            continue
        if not is_title_released(item):
            continue
        try:
            rel_date = date.fromisoformat(raw_rel)
        except ValueError:
            continue
        days_in_theaters = (today - rel_date).days
        if days_in_theaters < 0 or days_in_theaters > _THEATRICAL_WINDOW_DAYS:
            continue

        pop = float(item.get("popularity") or 0.0)
        votes = int(item.get("vote_count") or 0)
        genre_ids = set(item.get("genre_ids") or [])
        is_trending = int(item["id"]) in trending_ranks
        if pop < 80.0 and not (
            pop >= 35.0 and (is_trending or bool(genre_ids & _THEATRICAL_MAJOR_GENRES) or votes >= 500)
        ):
            continue

        preliminary.append(item)

    preliminary.sort(key=lambda m: float(m.get("popularity") or 0.0), reverse=True)

    candidates_to_verify = preliminary[:6]
    details_by_mid: dict[int, dict[str, Any]] = {}
    if candidates_to_verify:
        with ThreadPoolExecutor(max_workers=min(6, len(candidates_to_verify))) as pool:
            detail_futures = {
                int(item["id"]): pool.submit(
                    _call_in_app_context,
                    app_obj,
                    tmdb_service.get_movie_details,
                    int(item["id"]),
                    language=language,
                    append_to_response="release_dates",
                )
                for item in candidates_to_verify
            }
            for mid, fut in detail_futures.items():
                try:
                    details_by_mid[mid] = fut.result(timeout=_SPOTLIGHT_TMDB_FUTURE_TIMEOUT_SECONDS) or {}
                except (AppError, FuturesTimeoutError, Exception):
                    details_by_mid[mid] = {}

    verified: list[dict[str, Any]] = []
    for item in candidates_to_verify:
        mid = int(item["id"])
        details = details_by_mid.get(mid) or {}

        if details and not _has_verified_theatrical_release(details, target_region, today_iso):
            continue

        pop = float(details.get("popularity") or item.get("popularity") or 0.0)
        budget = int(details.get("budget") or 0)
        has_collection = bool(details.get("belongs_to_collection"))
        genre_ids = {g["id"] for g in (details.get("genres") or []) if g.get("id")} or set(
            item.get("genre_ids") or []
        )
        t_rank = trending_ranks.get(mid)

        score = pop
        if t_rank is not None:
            score += max(0.0, 500.0 - t_rank * 40.0)
        if has_collection:
            score += 350.0
        if budget >= 50_000_000:
            score += 250.0
        if genre_ids & _THEATRICAL_MAJOR_GENRES:
            score += 120.0

        verified.append(
            {
                "id": mid,
                "media_type": "movie",
                "title": str(details.get("title") or item.get("title") or "").strip(),
                "tagline": str(details.get("tagline") or "").strip(),
                "overview": str(details.get("overview") or item.get("overview") or "").strip(),
                "backdrop_path": details.get("backdrop_path") or item.get("backdrop_path"),
                "poster_path": details.get("poster_path") or item.get("poster_path"),
                "release_date": str(details.get("release_date") or item.get("release_date") or "").strip()[:10],
                "popularity": round(pop, 2),
                "theatrical_region": target_region,
                "now_showing": True,
                "is_franchise": has_collection,
                "_score": score,
            }
        )

    verified.sort(key=lambda c: (-c["_score"], -c["popularity"], c["id"]))
    clean_candidates = [{k: v for k, v in c.items() if k != "_score"} for c in verified]

    spotlight = None
    if clean_candidates:
        blockbuster_pool = [c for c in clean_candidates if float(c.get("popularity") or 0.0) >= 150.0]
        top_pool = blockbuster_pool[:4] if blockbuster_pool else clean_candidates[: min(2, len(clean_candidates))]
        day_hash = sum(ord(ch) * (idx + 1) for idx, ch in enumerate(today_iso))
        spotlight = top_pool[day_hash % len(top_pool)]

    payload = {
        "candidates": clean_candidates,
        "spotlight": spotlight,
        "region": target_region,
        "now_showing": bool(clean_candidates),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    if cache_enabled:
        try:
            upsert_cache_entry(
                cache_key=cache_key,
                endpoint="catalog:theatrical_spotlight",
                query_params={"region": target_region, "language": language, "date": today_iso},
                response_data=payload,
                ttl_seconds=10800,
            )
        except Exception:
            pass

    return payload
