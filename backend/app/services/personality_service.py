"""Factual cinematic personality evidence and confidence analysis service."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from itertools import combinations
from typing import Any

from app.models.movie_feature_model import get_movie_features_batch
from app.models.review_model import list_reviews
from app.models.user_movie_state_model import list_user_movie_states
from app.services import taste_profile_service
from app.utils.validators import validate_object_id

_MAINSTREAM_POPULARITY_THRESHOLD: float = 60.0


def _coerce_user_id(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def compute_evidence_hash(evidence: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash of factual personality evidence."""
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_personality_evidence(user_id: Any) -> dict[str, Any]:
    """Analyze actual CineMate user history into factual personality signals and confidence."""
    uid = _coerce_user_id(user_id)

    taste_profile = taste_profile_service.get_or_build_taste_profile(uid)
    states = list_user_movie_states(uid, limit=200)
    reviews = list_reviews(user_id=uid, include_removed=False, limit=100)

    engaged_states = [
        s
        for s in states
        if s.get("watched") or int(s.get("watch_count", 0)) > 0 or s.get("liked") or s.get("rating") is not None
    ]
    review_map: dict[tuple[int, str], dict[str, Any]] = {
        (int(r["tmdb_id"]), r["media_type"]): r for r in reviews
    }
    state_map: dict[tuple[int, str], dict[str, Any]] = {
        (int(s["tmdb_id"]), s["media_type"]): s for s in engaged_states
    }
    all_keys = sorted(set(state_map.keys()) | set(review_map.keys()))
    features_map = get_movie_features_batch(all_keys) if all_keys else {}

    genre_counts: Counter[str] = Counter()
    genre_combo_counts: Counter[str] = Counter()
    director_counts: Counter[str] = Counter()
    actor_counts: Counter[str] = Counter()
    verdict_counts: Counter[str] = Counter()
    ratings: list[float] = []
    watched_titles: list[dict[str, Any]] = []
    rewatched_titles: list[dict[str, Any]] = []
    mainstream_count = 0
    niche_count = 0

    for tid, mtype in all_keys:
        st = state_map.get((tid, mtype)) or {}
        rev = review_map.get((tid, mtype))
        feat = features_map.get((tid, mtype)) or {}
        snapshot = st.get("movie_snapshot") or {}

        title = str(feat.get("title") or snapshot.get("title") or "").strip()
        watch_count = int(st.get("watch_count", 0))
        watched = bool(st.get("watched")) or watch_count > 0
        rating = st.get("rating")

        if isinstance(rating, (int, float)) and not isinstance(rating, bool):
            ratings.append(float(rating))

        if rev:
            verdict_name = str(rev.get("verdict_label") or rev.get("verdict_id") or "").strip()
            if verdict_name:
                verdict_counts[verdict_name] += 1

        if watched and title:
            watched_titles.append({"tmdb_id": tid, "media_type": mtype, "title": title, "watch_count": watch_count})
        if watch_count > 1 and title:
            rewatched_titles.append({"tmdb_id": tid, "media_type": mtype, "title": title, "watch_count": watch_count})

        if feat:
            genre_names = sorted(
                {
                    str(g["name"]).strip()
                    for g in (feat.get("genres") or [])
                    if isinstance(g, dict) and g.get("name")
                }
            )
            for gname in genre_names:
                genre_counts[gname] += 1
            for g1, g2 in combinations(genre_names, 2):
                genre_combo_counts[f"{g1} + {g2}"] += 1

            for d in feat.get("directors") or []:
                if isinstance(d, dict) and d.get("name"):
                    director_counts[str(d["name"]).strip()] += 1
            for a in (feat.get("cast") or [])[:3]:
                if isinstance(a, dict) and a.get("name"):
                    actor_counts[str(a["name"]).strip()] += 1

            pop = feat.get("popularity")
            if isinstance(pop, (int, float)) and not isinstance(pop, bool) and pop > 0:
                if float(pop) >= _MAINSTREAM_POPULARITY_THRESHOLD:
                    mainstream_count += 1
                else:
                    niche_count += 1

    rewatched_titles.sort(key=lambda x: (-x["watch_count"], x["title"]))
    total_pop_classified = mainstream_count + niche_count
    mainstream_ratio = round(mainstream_count / total_pop_classified, 4) if total_pop_classified > 0 else 0.0
    niche_ratio = round(niche_count / total_pop_classified, 4) if total_pop_classified > 0 else 0.0

    supporting = taste_profile.get("supporting_activity") or {}
    evolving = supporting.get("evolving_interests") or {}
    confidence = float(taste_profile.get("confidence", 0.0))
    insufficient_activity = bool(taste_profile.get("insufficient_history", True))

    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
    evidence = {
        "titles_engaged": len(all_keys),
        "watched_count": len(watched_titles),
        "total_rewatches": sum(max(0, x["watch_count"] - 1) for x in rewatched_titles),
        "most_rewatched": rewatched_titles[0] if rewatched_titles else None,
        "sample_watched_titles": [x["title"] for x in watched_titles[:6]],
        "top_genres": [{"name": k, "count": v} for k, v in genre_counts.most_common(5)],
        "top_genre_combinations": [{"combo": k, "count": v} for k, v in genre_combo_counts.most_common(3)],
        "top_directors": [{"name": k, "count": v} for k, v in director_counts.most_common(3)],
        "top_actors": [{"name": k, "count": v} for k, v in actor_counts.most_common(3)],
        "ratings_count": len(ratings),
        "average_rating": avg_rating,
        "reviews_count": len(reviews),
        "verdict_distribution": dict(verdict_counts),
        "mainstream_count": mainstream_count,
        "niche_count": niche_count,
        "mainstream_ratio": mainstream_ratio,
        "niche_ratio": niche_ratio,
        "evolving_interests": {
            "rising_genres": [x["label"] for x in (evolving.get("rising_genres") or [])[:3]],
            "rising_themes": [x["label"] for x in (evolving.get("rising_themes") or [])[:3]],
            "rising_directors": [x["label"] for x in (evolving.get("rising_directors") or [])[:2]],
        },
        "confidence": confidence,
        "insufficient_activity": insufficient_activity,
    }
    return evidence
