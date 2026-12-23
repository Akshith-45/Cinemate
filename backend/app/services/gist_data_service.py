"""Rich cinematic dossier builder for the rebuilt CineMate Gist engine.

Collects the authenticated user's actual viewing history, ratings, written
reviews (preserving raw text for AI sentiment/irony analysis), genre and
language preferences, rewatches, and separate watchlist/collections metadata.
Never treats watchlist items as watched titles and never invents statistics.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.extensions import mongo
from app.models.collection_model import COLLECTIONS_COLLECTION
from app.models.movie_feature_model import get_movie_features_batch
from app.models.review_model import list_reviews
from app.models.user_movie_state_model import list_user_movie_states
from app.services.gist_prompt_service import SPOILER_POLICY_VERSION, sanitize_review_text_for_gist
from app.services.personality_service import build_personality_evidence, compute_evidence_hash
from app.utils.validators import validate_object_id


def _coerce_uid(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return round(num, 2)


def build_gist_dossier(user_id: Any) -> dict[str, Any]:
    """Build a complete, factual cinematic dossier for AI Gist interpretation.

    Returns a dictionary compatible with `evidence_snapshot` consumers
    (`watched_count`, `top_genres`, `top_directors`, `top_actors`, etc.)
    enriched with `viewing_history`, `ratings_summary`, `reviews_for_sentiment`,
    `watchlist_summary`, and `social_summary`.
    """
    uid = _coerce_uid(user_id)
    base_evidence = build_personality_evidence(uid)

    states = list_user_movie_states(uid, limit=200)
    reviews = list_reviews(user_id=uid, include_removed=False, limit=60)

    watched_states = [
        s for s in states if s.get("watched") or int(s.get("watch_count", 0)) > 0
    ]
    watchlist_only_states = [
        s
        for s in states
        if s.get("in_watchlist") and not (s.get("watched") or int(s.get("watch_count", 0)) > 0)
    ]
    liked_states = [s for s in states if s.get("liked")]

    keys_to_fetch = sorted(
        {
            (int(s["tmdb_id"]), str(s["media_type"]))
            for s in (watched_states + watchlist_only_states)
            if s.get("tmdb_id") is not None and s.get("media_type")
        }
        | {
            (int(r["tmdb_id"]), str(r["media_type"]))
            for r in reviews
            if r.get("tmdb_id") is not None and r.get("media_type")
        }
    )
    features_map = get_movie_features_batch(keys_to_fetch) if keys_to_fetch else {}

    def _title_for(tmdb_id: int, media_type: str, fallback: str = "") -> str:
        feat = features_map.get((tmdb_id, media_type)) or {}
        return str(feat.get("title") or fallback or f"TMDB #{tmdb_id}")

    # Viewing history (completed watches only — never watchlist)
    watched_sorted = sorted(
        watched_states,
        key=lambda s: str(s.get("watched_at") or s.get("updated_at") or ""),
        reverse=True,
    )
    viewing_history: list[dict[str, Any]] = []
    decade_counts: Counter[str] = Counter()
    genre_rating_buckets: dict[str, list[float]] = {}
    rated_items: list[dict[str, Any]] = []
    contradictions: list[str] = []

    for s in watched_sorted[:40]:
        tid = int(s["tmdb_id"])
        mtype = str(s["media_type"])
        feat = features_map.get((tid, mtype)) or {}
        title = _title_for(tid, mtype, str(s.get("title") or ""))
        watch_count = max(1, int(s.get("watch_count") or 1))
        rating = _safe_float(s.get("rating"))
        liked = bool(s.get("liked"))
        genres = [str(g) for g in (feat.get("genres") or []) if g]
        directors = [str(d) for d in (feat.get("directors") or []) if d]
        actors = [str(a) for a in (feat.get("actors") or []) if a][:4]
        rel_year = feat.get("release_year")
        if isinstance(rel_year, int) and rel_year >= 1900:
            decade_counts[f"{(rel_year // 10) * 10}s"] += 1

        if rating is not None:
            rated_items.append({"title": title, "media_type": mtype, "rating": rating, "genres": genres})
            for g in genres:
                genre_rating_buckets.setdefault(g, []).append(rating)
            if rating <= 4.5 and (watch_count >= 2 or liked):
                contradictions.append(
                    f"Rated '{title}' {rating}/10 yet "
                    + (f"rewatched it {watch_count} times" if watch_count >= 2 else "marked it as liked")
                    + "."
                )

        viewing_history.append(
            {
                "title": title,
                "media_type": mtype,
                "release_year": rel_year,
                "language": feat.get("original_language"),
                "genres": genres[:4],
                "directors": directors[:2],
                "actors": actors[:3],
                "watch_count": watch_count,
                "rating": rating,
                "liked": liked,
            }
        )

    # Ratings summary
    rating_values = [item["rating"] for item in rated_items]
    highest_rated = sorted(rated_items, key=lambda x: x["rating"], reverse=True)[:5]
    lowest_rated = sorted(rated_items, key=lambda x: x["rating"])[:5]
    genre_avg_ratings = [
        {
            "genre": g,
            "avg_rating": round(sum(vals) / len(vals), 2),
            "count": len(vals),
        }
        for g, vals in genre_rating_buckets.items()
        if vals
    ]
    genre_avg_ratings.sort(key=lambda x: (-x["avg_rating"], -x["count"]))

    ratings_summary = {
        "rated_count": len(rating_values),
        "average_rating": round(sum(rating_values) / len(rating_values), 2) if rating_values else None,
        "highest_rated": highest_rated,
        "lowest_rated": lowest_rated,
        "ratings_by_genre": genre_avg_ratings[:6],
    }

    # Reviews for AI sentiment & irony analysis (strictly exclude spoiler-marked reviews)
    state_by_key = {(int(s["tmdb_id"]), str(s["media_type"])): s for s in states if s.get("tmdb_id") is not None}
    reviews_for_sentiment: list[dict[str, Any]] = []
    for r in reviews:
        if r.get("contains_spoilers"):
            continue
        tid = int(r["tmdb_id"])
        mtype = str(r["media_type"])
        title = _title_for(tid, mtype)
        st = state_by_key.get((tid, mtype)) or {}
        st_rating = _safe_float(st.get("rating"))
        verdict = str(r.get("verdict_id") or "")
        body = sanitize_review_text_for_gist(r.get("body") or "")
        headline = sanitize_review_text_for_gist(r.get("title") or "")
        if st_rating is not None and st_rating >= 8.0 and verdict in {"skip", "timepass"}:
            contradictions.append(
                f"Gave '{title}' {st_rating}/10 but logged review verdict '{verdict}'."
            )
        elif st_rating is not None and st_rating <= 5.0 and verdict in {"masterpiece", "must_watch"}:
            contradictions.append(
                f"Rated '{title}' {st_rating}/10 yet marked review verdict '{verdict}'."
            )
        reviews_for_sentiment.append(
            {
                "title": title,
                "media_type": mtype,
                "verdict": verdict,
                "rating": st_rating,
                "headline": headline[:120],
                "body": body[:400],
                "likes_count": int(r.get("likes_count") or 0),
            }
        )
        if len(reviews_for_sentiment) >= 20:
            break

    # Watchlist (strictly separate from watched)
    watchlist_titles = [
        _title_for(int(s["tmdb_id"]), str(s["media_type"]), str(s.get("title") or ""))
        for s in watchlist_only_states[:12]
        if s.get("tmdb_id") is not None and s.get("media_type")
    ]

    # Collections count (safe read)
    collections_count = 0
    collection_names: list[str] = []
    try:
        db = mongo.get_db()
        cols = list(
            db[COLLECTIONS_COLLECTION]
            .find({"user_id": uid}, {"name": 1})
            .limit(10)
        )
        collections_count = db[COLLECTIONS_COLLECTION].count_documents({"user_id": uid})
        collection_names = [str(c.get("name") or "") for c in cols if c.get("name")]
    except Exception:
        collections_count = 0

    dossier = dict(base_evidence)
    dossier["viewing_history"] = viewing_history
    dossier["decade_distribution"] = [
        {"decade": dec, "count": cnt} for dec, cnt in decade_counts.most_common(6)
    ]
    dossier["ratings_summary"] = ratings_summary
    dossier["reviews_for_sentiment"] = reviews_for_sentiment
    dossier["contradictions"] = contradictions[:8]
    dossier["watchlist_summary"] = {
        "unwatched_watchlist_count": len(watchlist_only_states),
        "sample_titles": watchlist_titles,
    }
    dossier["liked_count"] = len(liked_states)
    dossier["collections_summary"] = {
        "count": collections_count,
        "names": collection_names[:6],
    }
    dossier["spoiler_policy_version"] = SPOILER_POLICY_VERSION
    return dossier


def compute_dossier_hash(dossier: dict[str, Any]) -> str:
    """Compute a deterministic hash for cache invalidation when user activity changes."""
    return compute_evidence_hash(dossier)
