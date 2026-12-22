"""Collaborative filtering recommendation service (user-user & item-item similarity)."""

from __future__ import annotations

import math
import time
from collections import defaultdict
from typing import Any

from bson import ObjectId
from flask import current_app

from app.extensions import mongo
from app.models.movie_feature_model import get_movie_features_batch
from app.models.recommendation_feedback_model import RECOMMENDATION_FEEDBACK_COLLECTION
from app.models.review_model import REVIEWS_COLLECTION
from app.models.user_movie_state_model import (
    USER_MOVIE_STATES_COLLECTION,
    list_user_movie_states,
)
from app.services import recommendation_feedback_service
from app.utils.errors import ValidationError
from app.utils.release_eligibility import is_title_released
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page

_ALLOWED_MEDIA_FILTERS = frozenset({"all", "movie", "tv"})
_VERDICT_WEIGHTS: dict[str, float] = {
    "masterpiece": 1.2,
    "worth_it": 0.7,
    "one_time_watch": 0.1,
    "skip": -1.5,
}
_FEEDBACK_WEIGHTS: dict[str, float] = {
    "liked": 1.0,
    "already_watched": 0.5,
    "disliked": -1.5,
    "not_interested": -2.0,
}

# Bounded in-process TTL cache keyed by (db_instance_id, user_id, media_type)
_COLLAB_CACHE: dict[tuple[int, str, str], tuple[float, dict[str, Any]]] = {}


def clear_collaborative_cache() -> None:
    """Clear the in-process collaborative similarity cache."""
    _COLLAB_CACHE.clear()


def _coerce_user_oid(user_id: Any) -> ObjectId:
    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _score_state_interaction(state: dict[str, Any]) -> float | None:
    watched = bool(state.get("watched"))
    watch_count = int(state.get("watch_count", 0))
    liked = bool(state.get("liked"))
    rating = state.get("rating")

    if not (watched or watch_count > 0 or liked or rating is not None):
        return None

    score = 0.0
    if watched or watch_count > 0:
        score += 1.0
        if watch_count > 1:
            score += min(1.5, 0.5 * (watch_count - 1))
    if liked:
        score += 1.2
    if isinstance(rating, (int, float)) and not isinstance(rating, bool):
        r = float(rating)
        if r >= 7.0:
            score += (r - 6.0) * 0.6
        elif r >= 5.5:
            score += (r - 5.0) * 0.2
        else:
            score -= (5.5 - r) * 0.7
    return round(score, 4)


def _cosine_similarity(vec_a: dict[tuple[str, int], float], vec_b: dict[tuple[str, int], float]) -> tuple[float, int]:
    common = set(vec_a.keys()) & set(vec_b.keys())
    if not common:
        return 0.0, 0
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0, len(common)
    raw_cos = dot / (norm_a * norm_b)
    # Shrinkage prevents 1-title overlap from dominating similarity
    shrinkage = len(common) / (len(common) + 2.0)
    return round(raw_cos * shrinkage, 6), len(common)


def _build_user_interaction_vector(
    user_oid: ObjectId,
    *,
    media_type: str,
) -> tuple[dict[tuple[str, int], float], set[tuple[str, int]], dict[tuple[str, int], dict[str, Any]]]:
    db = mongo.get_db()
    mtype_arg = None if media_type == "all" else media_type
    states = list_user_movie_states(user_oid, media_type=mtype_arg, limit=200)

    vector: dict[tuple[str, int], float] = {}
    watched_keys: set[tuple[str, int]] = set()
    snapshots: dict[tuple[str, int], dict[str, Any]] = {}

    for st in states:
        key = (st["media_type"], int(st["tmdb_id"]))
        if st.get("watched"):
            watched_keys.add(key)
        if st.get("movie_snapshot"):
            snapshots[key] = st["movie_snapshot"]
        s = _score_state_interaction(st)
        if s is not None:
            vector[key] = s

    rev_query: dict[str, Any] = {"user_id": user_oid, "status": "active"}
    if mtype_arg is not None:
        rev_query["media_type"] = mtype_arg
    for rev in db[REVIEWS_COLLECTION].find(rev_query).limit(100):
        key = (rev["media_type"], int(rev["tmdb_id"]))
        verdict_id = str(rev.get("verdict_id") or "").strip().lower()
        vector[key] = round(vector.get(key, 0.0) + _VERDICT_WEIGHTS.get(verdict_id, 0.3), 4)

    fb_map = recommendation_feedback_service.get_feedback_map(user_oid, media_type=mtype_arg)
    for key, fb in fb_map.items():
        ftype = fb["feedback_type"]
        if ftype == "already_watched":
            watched_keys.add(key)
        vector[key] = round(vector.get(key, 0.0) + _FEEDBACK_WEIGHTS.get(ftype, 0.0), 4)

    return vector, watched_keys, snapshots


def compute_collaborative_signals(
    user_id: Any,
    *,
    media_type: str = "all",
    use_cache: bool = True,
) -> dict[str, Any]:
    """Compute user-user and item-item collaborative candidate scores with TTL caching."""
    uid = _coerce_user_oid(user_id)
    normalized_media = (media_type or "all").strip().lower()
    if normalized_media not in _ALLOWED_MEDIA_FILTERS:
        raise ValidationError(
            message="Validation failed",
            errors={"media_type": "Must be 'all', 'movie', or 'tv'."},
        )

    db = mongo.get_db()
    cache_ttl = max(0, int(current_app.config.get("COLLAB_SIMILARITY_CACHE_TTL", 900)))
    cache_key = (id(db), str(uid), normalized_media)
    now_ts = time.monotonic()

    if use_cache and cache_ttl > 0 and cache_key in _COLLAB_CACHE:
        expires_at, cached_payload = _COLLAB_CACHE[cache_key]
        if now_ts < expires_at:
            return cached_payload

    target_vec, watched_keys, target_snapshots = _build_user_interaction_vector(
        uid,
        media_type=normalized_media,
    )
    if not target_vec:
        empty_result = {
            "collaborative_ready": False,
            "neighbor_count": 0,
            "candidates": {},
            "watched_keys": watched_keys,
        }
        return empty_result

    target_tmdb_ids = sorted({tid for _, tid in target_vec.keys()})[:200]
    state_query: dict[str, Any] = {
        "tmdb_id": {"$in": target_tmdb_ids},
        "user_id": {"$ne": uid},
    }
    if normalized_media != "all":
        state_query["media_type"] = normalized_media

    neighbor_ids: set[ObjectId] = set()
    for doc in db[USER_MOVIE_STATES_COLLECTION].find(state_query, {"user_id": 1}).limit(500):
        neighbor_ids.add(doc["user_id"])

    if not neighbor_ids:
        empty_result = {
            "collaborative_ready": False,
            "neighbor_count": 0,
            "candidates": {},
            "watched_keys": watched_keys,
        }
        return empty_result

    neighbor_list = sorted(neighbor_ids, key=str)[:100]
    n_state_query: dict[str, Any] = {"user_id": {"$in": neighbor_list}}
    if normalized_media != "all":
        n_state_query["media_type"] = normalized_media

    neighbor_vectors: dict[ObjectId, dict[tuple[str, int], float]] = defaultdict(dict)
    item_snapshots: dict[tuple[str, int], dict[str, Any]] = dict(target_snapshots)
    item_positive_users: dict[tuple[str, int], set[ObjectId]] = defaultdict(set)

    for st in db[USER_MOVIE_STATES_COLLECTION].find(n_state_query).limit(2500):
        n_uid = st["user_id"]
        key = (st["media_type"], int(st["tmdb_id"]))
        if st.get("movie_snapshot") and key not in item_snapshots:
            item_snapshots[key] = st["movie_snapshot"]
        s = _score_state_interaction(st)
        if s is not None:
            neighbor_vectors[n_uid][key] = s
            if s > 0:
                item_positive_users[key].add(n_uid)

    # Incorporate neighbor active reviews and feedback for fuller signals
    n_rev_query: dict[str, Any] = {"user_id": {"$in": neighbor_list}, "status": "active"}
    if normalized_media != "all":
        n_rev_query["media_type"] = normalized_media
    for rev in db[REVIEWS_COLLECTION].find(n_rev_query).limit(1000):
        n_uid = rev["user_id"]
        key = (rev["media_type"], int(rev["tmdb_id"]))
        verdict_id = str(rev.get("verdict_id") or "").strip().lower()
        neighbor_vectors[n_uid][key] = round(
            neighbor_vectors[n_uid].get(key, 0.0) + _VERDICT_WEIGHTS.get(verdict_id, 0.3),
            4,
        )

    n_fb_query: dict[str, Any] = {"user_id": {"$in": neighbor_list}}
    if normalized_media != "all":
        n_fb_query["media_type"] = normalized_media
    for fb in db[RECOMMENDATION_FEEDBACK_COLLECTION].find(n_fb_query).limit(1000):
        n_uid = fb["user_id"]
        key = (fb["media_type"], int(fb["tmdb_id"]))
        neighbor_vectors[n_uid][key] = round(
            neighbor_vectors[n_uid].get(key, 0.0) + _FEEDBACK_WEIGHTS.get(fb["feedback_type"], 0.0),
            4,
        )

    max_neighbors = max(1, int(current_app.config.get("COLLAB_MAX_NEIGHBORS", 25)))
    scored_neighbors: list[tuple[float, int, ObjectId]] = []
    for n_uid, n_vec in neighbor_vectors.items():
        sim, common_cnt = _cosine_similarity(target_vec, n_vec)
        if sim > 0.05:
            scored_neighbors.append((sim, common_cnt, n_uid))

    scored_neighbors.sort(key=lambda x: (-x[0], -x[1], str(x[2])))
    top_neighbors = scored_neighbors[:max_neighbors]

    if not top_neighbors:
        empty_result = {
            "collaborative_ready": False,
            "neighbor_count": 0,
            "candidates": {},
            "watched_keys": watched_keys,
        }
        return empty_result

    # Positive target items for item-item co-occurrence boost
    target_positive_items = {k for k, v in target_vec.items() if v > 0}
    target_item_supporters: dict[tuple[str, int], set[ObjectId]] = defaultdict(set)
    for n_uid, n_vec in neighbor_vectors.items():
        for k in target_positive_items:
            if n_vec.get(k, 0.0) > 0:
                target_item_supporters[k].add(n_uid)

    user_sim_numer: dict[tuple[str, int], float] = defaultdict(float)
    user_sim_denom: dict[tuple[str, int], float] = defaultdict(float)
    positive_neighbor_count: dict[tuple[str, int], int] = defaultdict(int)

    for sim, _, n_uid in top_neighbors:
        for key, n_score in neighbor_vectors[n_uid].items():
            if n_score == 0.0:
                continue
            user_sim_numer[key] += sim * n_score
            user_sim_denom[key] += sim
            if n_score > 0:
                positive_neighbor_count[key] += 1

    candidates: dict[tuple[str, int], dict[str, Any]] = {}
    for key, numer in user_sim_numer.items():
        denom = user_sim_denom[key]
        if denom <= 0.0:
            continue
        raw_user_cf = numer / denom
        if raw_user_cf <= 0.0:
            continue

        # Item-item similarity against target user's positively rated titles
        cand_supporters = item_positive_users.get(key, set())
        item_cf = 0.0
        if cand_supporters and target_item_supporters:
            best_item_sim = 0.0
            for t_key, t_supporters in target_item_supporters.items():
                inter = len(cand_supporters & t_supporters)
                if inter > 0:
                    denom_ii = math.sqrt(len(cand_supporters) * len(t_supporters))
                    if denom_ii > 0:
                        best_item_sim = max(best_item_sim, inter / denom_ii)
            item_cf = best_item_sim

        # Inverse user frequency dampening to prevent mega-popular titles from dominating
        supporters = max(1, positive_neighbor_count.get(key, 1))
        pop_dampen = 1.0 / math.log1p(1.0 + supporters)
        combined_cf = (0.75 * raw_user_cf + 0.25 * item_cf * 2.0) * (0.65 + 0.35 * pop_dampen)

        candidates[key] = {
            "tmdb_id": key[1],
            "media_type": key[0],
            "collaborative_score": round(combined_cf, 4),
            "user_similarity_score": round(raw_user_cf, 4),
            "item_similarity_score": round(item_cf, 4),
            "similar_user_support": supporters,
            "snapshot": item_snapshots.get(key) or {},
        }

    result = {
        "collaborative_ready": bool(candidates),
        "neighbor_count": len(top_neighbors),
        "candidates": candidates,
        "watched_keys": watched_keys,
    }
    if use_cache and cache_ttl > 0:
        _COLLAB_CACHE[cache_key] = (now_ts + cache_ttl, result)
    return result


def get_collaborative_recommendations(
    user_id: Any,
    *,
    media_type: str = "all",
    include_watched: bool = False,
    page: int = 1,
    limit: int = 20,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Return paginated, explainable collaborative filtering recommendations."""
    uid = _coerce_user_oid(user_id)
    validated_page = validate_pagination_page(page, field_name="page")
    validated_limit = int(
        validate_number_range(limit, "limit", min_val=1, max_val=50, integer_only=True)
    )

    signals = compute_collaborative_signals(uid, media_type=media_type, use_cache=use_cache)
    watched_keys = signals["watched_keys"]
    feedback_map = recommendation_feedback_service.get_feedback_map(
        uid,
        media_type=None if media_type == "all" else media_type,
    )

    candidate_items: list[dict[str, Any]] = []
    lookup_pairs: list[tuple[int, str]] = []

    for key, info in signals["candidates"].items():
        fb = feedback_map.get(key)
        fb_type = fb["feedback_type"] if fb else None
        if fb_type in {"not_interested", "disliked"}:
            continue
        is_watched = key in watched_keys or fb_type == "already_watched"
        if not include_watched and is_watched:
            continue
        lookup_pairs.append((key[1], key[0]))
        candidate_items.append({**info, "already_watched": is_watched})

    features_map = get_movie_features_batch(lookup_pairs) if lookup_pairs else {}
    enriched: list[dict[str, Any]] = []
    for item in candidate_items:
        feat = features_map.get((item["tmdb_id"], item["media_type"])) or {}
        snap = item.get("snapshot") or {}
        rel_date = feat.get("release_date") or snap.get("release_date") or ""
        if not is_title_released({"release_date": rel_date, "status": feat.get("status")}):
            continue
        supporters = int(item["similar_user_support"])
        explanation = (
            f"Enjoyed by {supporters} CineMate user(s) with similar taste and rating patterns."
            if item["item_similarity_score"] < 0.3
            else f"Popular among {supporters} user(s) with similar ratings to titles you enjoyed."
        )
        enriched.append(
            {
                "tmdb_id": item["tmdb_id"],
                "media_type": item["media_type"],
                "title": feat.get("title") or snap.get("title") or "",
                "poster_path": feat.get("poster_path") or snap.get("poster_path"),
                "release_date": rel_date,
                "release_year": feat.get("release_year") or snap.get("release_year"),
                "genres": list(feat.get("genres") or []),
                "popularity": feat.get("popularity") or 0.0,
                "vote_average": feat.get("vote_average") or 0.0,
                "collaborative_score": item["collaborative_score"],
                "user_similarity_score": item["user_similarity_score"],
                "item_similarity_score": item["item_similarity_score"],
                "similar_user_support": supporters,
                "already_watched": item["already_watched"],
                "explanation": explanation,
            }
        )

    enriched.sort(
        key=lambda x: (
            -float(x["collaborative_score"]),
            -int(x["similar_user_support"]),
            x["media_type"],
            int(x["tmdb_id"]),
        )
    )

    total = len(enriched)
    total_pages = math.ceil(total / validated_limit) if total > 0 else 0
    start = (validated_page - 1) * validated_limit
    page_items = enriched[start : start + validated_limit]

    return {
        "user_id": str(uid),
        "items": page_items,
        "pagination": {
            "page": validated_page,
            "limit": validated_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": validated_page < total_pages,
            "has_prev": validated_page > 1 and total_pages > 0,
        },
        "collaborative_ready": bool(total > 0),
        "neighbor_count": signals["neighbor_count"],
        "fallback_used": not bool(total > 0),
    }
