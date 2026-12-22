"""Dedicated Hidden Gems recommendation engine (Phase 3.6)."""

from __future__ import annotations

import math
from typing import Any

from flask import current_app

from app.models.movie_feature_model import list_movie_features
from app.models.user_movie_state_model import list_user_movie_states
from app.services import (
    collaborative_service,
    movie_feature_service,
    preference_service,
    recommendation_feedback_service,
    recommendation_service,
    tmdb_service,
)
from app.services.recommendation_ranking import (
    diversify_and_rank_candidates,
    resolve_ranking_config,
)
from app.utils.errors import ValidationError
from app.utils.release_eligibility import is_title_released
from app.utils.validators import (
    validate_media_type,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
)

_ALLOWED_MEDIA_FILTERS = frozenset({"all", "movie", "tv"})
_DEFAULT_MAX_POPULARITY: float = 45.0
_DEFAULT_MIN_RATING: float = 6.8


def _coerce_user_oid(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def get_hidden_gems(
    user_id: Any,
    *,
    media_type: str = "all",
    max_popularity: float = _DEFAULT_MAX_POPULARITY,
    min_vote_average: float = _DEFAULT_MIN_RATING,
    exclude_keys: set[tuple[str, int]] | None = None,
    page: int = 1,
    limit: int = 12,
    use_collab_cache: bool = True,
) -> dict[str, Any]:
    """Discover lesser-known, high-quality movies/TV matching actual user taste."""
    oid = _coerce_user_oid(user_id)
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

    combined_vector = preference_service.get_combined_taste_vector(oid)
    has_taste_signal = bool(combined_vector.get("ready_for_recommendations"))

    collab_signals = collaborative_service.compute_collaborative_signals(
        oid,
        media_type=normalized_media,
        use_cache=use_collab_cache,
    )
    collab_candidates = collab_signals.get("candidates") or {}

    states = list_user_movie_states(
        oid,
        media_type=None if normalized_media == "all" else validate_media_type(normalized_media, "media_type"),
        limit=200,
    )
    watched_keys: set[tuple[str, int]] = {
        (s["media_type"], int(s["tmdb_id"])) for s in states if s.get("watched")
    }
    for s in states:
        rating = s.get("rating")
        if isinstance(rating, (int, float)) and float(rating) <= 5.0:
            watched_keys.add((s["media_type"], int(s["tmdb_id"])))

    feedback_map = recommendation_feedback_service.get_feedback_map(
        oid,
        media_type=None if normalized_media == "all" else normalized_media,
    )

    pool_limit = int(current_app.config.get("REC_CANDIDATE_POOL_LIMIT", 200))
    candidates = list_movie_features(
        media_type=None if normalized_media == "all" else normalized_media,
        limit=pool_limit,
        skip=0,
    )

    eligible_gem_count = sum(
        1
        for f in candidates
        if isinstance(f.get("popularity"), (int, float))
        and float(f["popularity"]) <= max_popularity
        and isinstance(f.get("vote_average"), (int, float))
        and float(f["vote_average"]) >= min_vote_average
    )
    if eligible_gem_count < 4 and normalized_media in {"all", "movie"} and current_app.config.get("TMDB_ACCESS_TOKEN"):
        existing_keys = {(f["media_type"], int(f["tmdb_id"])) for f in candidates}
        try:
            disc = tmdb_service.discover_movies(sort_by="vote_average.desc", page=3)
            added = 0
            for item in disc.get("results") or []:
                if added >= 6:
                    break
                tid = item.get("id")
                if not tid or ("movie", int(tid)) in existing_keys:
                    continue
                pop_val = item.get("popularity")
                vote_val = item.get("vote_average")
                if isinstance(pop_val, (int, float)) and float(pop_val) > max_popularity:
                    continue
                if isinstance(vote_val, (int, float)) and float(vote_val) < min_vote_average:
                    continue
                try:
                    extracted = movie_feature_service.extract_and_store_features(tid, "movie")
                    candidates.append(extracted)
                    existing_keys.add(("movie", int(tid)))
                    added += 1
                except Exception:
                    continue
        except Exception:
            pass

    weights = recommendation_service._get_scoring_weights()
    ranking_config = resolve_ranking_config(diversity_strength=0.45, novelty_strength=0.35)
    excluded = exclude_keys or set()

    scored_gems: list[dict[str, Any]] = []
    features_by_key: dict[tuple[str, int], dict[str, Any]] = {}

    for feature in candidates:
        if not is_title_released(feature):
            continue
        key = (feature["media_type"], int(feature["tmdb_id"]))
        if key in excluded or key in watched_keys:
            continue

        fb = feedback_map.get(key)
        if fb and fb["feedback_type"] in {"not_interested", "disliked", "already_watched"}:
            continue

        pop = feature.get("popularity")
        vote_avg = feature.get("vote_average")
        if not isinstance(pop, (int, float)) or isinstance(pop, bool) or float(pop) > max_popularity:
            continue
        if not isinstance(vote_avg, (int, float)) or isinstance(vote_avg, bool) or float(vote_avg) < min_vote_average:
            continue

        scored = recommendation_service._score_candidate(
            feature,
            combined_vector=combined_vector,
            weights=weights,
            already_watched=False,
            watch_count=0,
            fallback_used=not has_taste_signal,
        )
        collab_info = collab_candidates.get(key)
        cf_score = float(collab_info["collaborative_score"]) if collab_info else 0.0
        supporters = int(collab_info["similar_user_support"]) if collab_info else 0

        # Do not recommend obscure titles without genuine topical/creative or collaborative relevance
        dim_scores = scored.get("dimension_scores") or {}
        core_match = sum(
            max(0.0, float(dim_scores.get(dim, 0.0)))
            for dim in ("genres", "themes", "keywords", "patterns", "tones", "directors", "actors")
        )
        if has_taste_signal and ((core_match <= 0.0 and cf_score <= 0.0) or (float(scored["content_score"]) <= 0.0 and cf_score <= 0.0)):
            continue

        obscurity_bonus = max(0.0, 1.0 - (float(pop) / max(1.0, max_popularity)))
        quality_bonus = min(1.0, float(vote_avg) / 10.0)
        scored["content_score"] = round(
            float(scored["content_score"]) + 0.30 * cf_score + 0.25 * obscurity_bonus + 0.20 * quality_bonus,
            4,
        )
        scored["collaborative_score"] = round(cf_score, 4)
        scored["similar_user_support"] = supporters
        scored["is_hidden_gem"] = True

        # Factual hidden gem explanation
        reasons = scored.get("reasons") or []
        top_labels = [r["label"] for r in reasons if r.get("contribution", 0) > 0][:2]
        if top_labels and supporters > 0:
            scored["explanation"] = (
                f"Hidden gem ({float(vote_avg):.1f}/10) matching {' & '.join(top_labels)}, "
                f"also enjoyed by {supporters} user(s) with similar taste."
            )
        elif top_labels:
            scored["explanation"] = (
                f"Lesser-known {float(vote_avg):.1f}/10 gem matching your interest in {' and '.join(top_labels)}."
            )
        else:
            scored["explanation"] = (
                f"Acclaimed lesser-known pick ({float(vote_avg):.1f}/10) curated for discovery."
            )

        features_by_key[key] = feature
        scored_gems.append(scored)

    ranked = diversify_and_rank_candidates(
        scored_gems,
        features_by_key=features_by_key,
        ranking_config=ranking_config,
        has_taste_signal=has_taste_signal,
        media_type_filter=normalized_media,
    )

    total = len(ranked)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    page_items = ranked[start : start + validated_limit]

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
        "cold_start": not has_taste_signal,
        "filters": {
            "media_type": normalized_media,
            "max_popularity": max_popularity,
            "min_vote_average": min_vote_average,
        },
    }
