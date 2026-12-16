"""Social taste compatibility service comparing two CineMate users safely."""

from __future__ import annotations

import math
from typing import Any

from bson import ObjectId

from app.extensions import mongo
from app.models.follow_model import is_following_user
from app.models.movie_feature_model import get_movie_features_batch
from app.models.user_model import USER_COLLECTION
from app.models.user_movie_state_model import list_user_movie_states
from app.services import preference_service, taste_profile_service
from app.utils.errors import AuthorizationError, NotFoundError
from app.utils.validators import validate_object_id


def _coerce_oid(user_id: Any, field_name: str) -> ObjectId:
    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, field_name)


def _cosine(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    common = set(vec_a.keys()) & set(vec_b.keys())
    if not common:
        return 0.0
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def compare_user_tastes(requester_id: Any, target_user_id: Any) -> dict[str, Any]:
    """Compare two users' cinematic preferences while enforcing privacy settings."""
    req_oid = _coerce_oid(requester_id, "requester_id")
    tgt_oid = _coerce_oid(target_user_id, "target_user_id")

    db = mongo.get_db()
    req_user = db[USER_COLLECTION].find_one({"_id": req_oid})
    if not req_user:
        raise NotFoundError(message="Requesting user not found.", code="USER_NOT_FOUND")

    tgt_user = db[USER_COLLECTION].find_one({"_id": tgt_oid})
    if not tgt_user:
        raise NotFoundError(message="Target user not found.", code="USER_NOT_FOUND")

    tgt_privacy = tgt_user.get("privacy_settings") or {}
    if str(req_oid) != str(tgt_oid):
        visibility = tgt_privacy.get("profile_visibility", "public")
        if visibility == "private":
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if visibility == "followers" and not is_following_user(req_oid, tgt_oid):
            raise AuthorizationError(
                message="This user's profile is visible to followers only.",
                code="FORBIDDEN_FOLLOWERS_ONLY",
            )

    vec_a = preference_service.get_combined_taste_vector(req_oid)
    vec_b = preference_service.get_combined_taste_vector(tgt_oid)
    prof_a = taste_profile_service.get_or_build_taste_profile(req_oid)
    prof_b = taste_profile_service.get_or_build_taste_profile(tgt_oid)

    tags_a = vec_a.get("combined_tag_scores") or {}
    tags_b = vec_b.get("combined_tag_scores") or {}
    vector_cos = _cosine(tags_a, tags_b)

    genres_a = {g["label"]: g["score"] for g in (prof_a.get("preferred_genres") or []) if g.get("score", 0) > 0}
    genres_b = {g["label"]: g["score"] for g in (prof_b.get("preferred_genres") or []) if g.get("score", 0) > 0}
    # Also include positive explicit genres
    for g in ((vec_a.get("explicit_preferences") or {}).get("genres") or {}).get("positive") or []:
        genres_a.setdefault(g["label"], g["weight"])
    for g in ((vec_b.get("explicit_preferences") or {}).get("genres") or {}).get("positive") or []:
        genres_b.setdefault(g["label"], g["weight"])

    shared_genres = sorted(set(genres_a.keys()) & set(genres_b.keys()))
    genre_union = set(genres_a.keys()) | set(genres_b.keys())
    genre_jaccard = (len(shared_genres) / len(genre_union)) if genre_union else 0.0

    themes_a = {t["label"] for t in (prof_a.get("favourite_themes") or []) if t.get("score", 0) > 0}
    themes_b = {t["label"] for t in (prof_b.get("favourite_themes") or []) if t.get("score", 0) > 0}
    shared_themes = sorted(themes_a & themes_b)

    dirs_a = {d["name"]: d["person_id"] for d in (prof_a.get("favourite_directors") or []) if d.get("score", 0) > 0}
    dirs_b = {d["name"]: d["person_id"] for d in (prof_b.get("favourite_directors") or []) if d.get("score", 0) > 0}
    shared_directors = sorted(set(dirs_a.keys()) & set(dirs_b.keys()))

    actors_a = {a["name"]: a["person_id"] for a in (prof_a.get("favourite_actors") or []) if a.get("score", 0) > 0}
    actors_b = {a["name"]: a["person_id"] for a in (prof_b.get("favourite_actors") or []) if a.get("score", 0) > 0}
    shared_actors = sorted(set(actors_a.keys()) & set(actors_b.keys()))

    states_a = list_user_movie_states(req_oid, limit=200)
    states_b = list_user_movie_states(tgt_oid, limit=200)
    map_a = {(int(s["tmdb_id"]), s["media_type"]): s for s in states_a}
    map_b = {(int(s["tmdb_id"]), s["media_type"]): s for s in states_b}

    watched_a = {k for k, s in map_a.items() if s.get("watched")}
    watched_b = {k for k, s in map_b.items() if s.get("watched")}
    common_watched_keys = sorted(watched_a & watched_b)

    rating_diffs: list[float] = []
    for k in sorted(set(map_a.keys()) & set(map_b.keys())):
        ra = map_a[k].get("rating")
        rb = map_b[k].get("rating")
        if isinstance(ra, (int, float)) and isinstance(rb, (int, float)):
            rating_diffs.append(abs(float(ra) - float(rb)))

    rating_alignment = (
        round(max(0.0, 1.0 - (sum(rating_diffs) / len(rating_diffs)) / 9.5), 4)
        if rating_diffs
        else None
    )

    # Mutual discoveries grounded in actual positive watches/likes/ratings
    discoveries_for_requester_keys = [
        k for k, sb in map_b.items()
        if k not in watched_a and (sb.get("liked") or (isinstance(sb.get("rating"), (int, float)) and float(sb["rating"]) >= 7.5))
    ][:5]
    discoveries_for_target_keys = [
        k for k, sa in map_a.items()
        if k not in watched_b and (sa.get("liked") or (isinstance(sa.get("rating"), (int, float)) and float(sa["rating"]) >= 7.5))
    ][:5]

    all_lookup_keys = list(set(common_watched_keys[:10]) | set(discoveries_for_requester_keys) | set(discoveries_for_target_keys))
    features_map = get_movie_features_batch(all_lookup_keys) if all_lookup_keys else {}

    def _title_entry(key: tuple[int, str], st_map: dict[tuple[int, str], dict[str, Any]]) -> dict[str, Any]:
        feat = features_map.get(key) or {}
        snap = (st_map.get(key) or {}).get("movie_snapshot") or {}
        return {
            "tmdb_id": key[0],
            "media_type": key[1],
            "title": feat.get("title") or snap.get("title") or "",
        }

    common_watched = [_title_entry(k, map_a) for k in common_watched_keys[:10]]
    discoveries_for_requester = [_title_entry(k, map_b) for k in discoveries_for_requester_keys]
    discoveries_for_target = [_title_entry(k, map_a) for k in discoveries_for_target_keys]

    differences = {
        "unique_to_requester_genres": sorted(set(genres_a.keys()) - set(genres_b.keys()))[:5],
        "unique_to_target_genres": sorted(set(genres_b.keys()) - set(genres_a.keys()))[:5],
    }

    has_sufficient_data = bool(tags_a) and bool(tags_b)
    if not has_sufficient_data:
        compatibility_score = 0.0
    else:
        cos_norm = max(0.0, (vector_cos + 1.0) / 2.0) if vector_cos < 0 else vector_cos
        creator_bonus = min(1.0, (len(shared_directors) * 0.4 + len(shared_actors) * 0.25))
        rating_component = rating_alignment if rating_alignment is not None else cos_norm
        raw_score = 0.45 * cos_norm + 0.25 * genre_jaccard + 0.15 * creator_bonus + 0.15 * rating_component
        compatibility_score = round(min(100.0, max(0.0, raw_score * 100.0)), 1)

    return {
        "requester_id": str(req_oid),
        "target_user_id": str(tgt_oid),
        "target_username": tgt_user.get("username"),
        "target_display_name": tgt_user.get("display_name", ""),
        "compatibility_score": compatibility_score,
        "insufficient_overlap": not has_sufficient_data,
        "shared_genres": shared_genres,
        "shared_themes": shared_themes,
        "shared_directors": shared_directors,
        "shared_actors": shared_actors,
        "rating_alignment": rating_alignment,
        "shared_rated_count": len(rating_diffs),
        "common_watched_count": len(common_watched_keys),
        "common_watched": common_watched,
        "differences": differences,
        "discoveries_for_requester": discoveries_for_requester,
        "discoveries_for_target": discoveries_for_target,
    }
