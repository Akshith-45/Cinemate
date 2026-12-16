"""Persistent user taste-profile calculation and incremental update service."""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from typing import Any

from flask import current_app, has_app_context

from app.models.activity_event_model import list_activity_events
from app.models.movie_feature_model import get_movie_feature, get_movie_features_batch
from app.models.review_model import get_active_user_review, list_reviews
from app.models.taste_profile_model import (
    apply_taste_contribution_ledger_delta,
    clear_taste_profile_ledger_pending,
    count_taste_contributions,
    get_taste_contribution,
    get_taste_profile,
    replace_user_baseline_ledger,
    upsert_taste_profile,
)
from app.models.user_model import utc_now
from app.models.user_movie_state_model import get_user_movie_state, list_user_movie_states
from app.services import movie_feature_service
from app.utils.errors import DatabaseConnectionError
from app.utils.validators import validate_media_type, validate_object_id, validate_tmdb_id

logger = logging.getLogger(__name__)

_RECENCY_HALF_LIFE_DAYS: float = 90.0
_VERDICT_SIGNAL_WEIGHTS: dict[str, float] = {
    "masterpiece": 1.8,
    "worth_it": 1.0,
    "one_time_watch": 0.15,
    "skip": -1.6,
}


def _extract_feature_if_missing(tmdb_id: int, media_type: str) -> dict[str, Any] | None:
    """Safely extract and persist TMDB movie_features for engaged titles when missing."""
    if not has_app_context() or not current_app.config.get("TMDB_ACCESS_TOKEN"):
        return None
    try:
        return movie_feature_service.extract_and_store_features(tmdb_id, media_type)
    except Exception as exc:
        logger.warning(
            "Unable to backfill movie_features during taste calculation",
            extra={"tmdb_id": tmdb_id, "media_type": media_type, "error_type": type(exc).__name__},
        )
        return None


def _as_utc(dt: datetime | str | None) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _compute_recency_multiplier(interaction_at: datetime | None, reference_now: datetime) -> float:
    """Bounded recency decay in [0.5, 1.0]; recent interactions weigh up to 2x older ones."""
    if interaction_at is None:
        return 0.75
    dt = _as_utc(interaction_at)
    ref = _as_utc(reference_now) or utc_now()
    if dt is None:
        return 0.75
    age_days = max(0.0, (ref - dt).total_seconds() / 86400.0)
    return round(0.5 + 0.5 * math.exp(-age_days / _RECENCY_HALF_LIFE_DAYS), 4)


def _compute_item_signal_weight(
    state: dict[str, Any] | None,
    review: dict[str, Any] | None,
    reference_now: datetime,
) -> tuple[float, datetime | None, bool]:
    """
    Compute deterministic weighted preference signal for one (tmdb_id, media_type) item.

    Never infers preferences from unviewed watchlist entries or detail_viewed events.
    Returns (signed_weight, latest_interaction_at, is_engaged).
    """
    watched = bool(state and state.get("watched"))
    watch_count = int(state.get("watch_count", 0)) if state else 0
    liked = bool(state and state.get("liked"))
    rating = state.get("rating") if state else None
    has_review = review is not None

    # Do not infer preferences from unviewed watchlist-only entries or removed watch flags
    if not (watched or liked or rating is not None or has_review):
        return 0.0, None, False

    raw_weight = 0.0
    # Watching a title once alone does NOT imply the user liked it; only active rewatches (>1) add positive signal.
    if watched and watch_count > 1:
        raw_weight += min(1.5, 0.6 * (watch_count - 1))

    verdict_id = str(review.get("verdict_id") or "").strip().lower() if review is not None else ""
    verdict_weight = _VERDICT_SIGNAL_WEIGHTS.get(verdict_id, 0.3) if review is not None else 0.0

    # Prevent conflicting/duplicate stacking between verdicts, likes, and ratings
    if verdict_id == "skip":
        # Negative verdict overrides stale positive like/rewatch signals
        raw_weight = verdict_weight
        if isinstance(rating, (int, float)) and not isinstance(rating, bool) and float(rating) <= 5.0:
            raw_weight -= (5.5 - float(rating)) * 0.4
    else:
        like_bonus = 1.2 if liked else 0.0
        if review is not None and verdict_weight > 0 and like_bonus > 0:
            raw_weight += min(2.2, like_bonus + verdict_weight)
        else:
            raw_weight += like_bonus + verdict_weight

        if isinstance(rating, (int, float)) and not isinstance(rating, bool):
            r = float(rating)
            if r >= 7.0:
                raw_weight += (r - 6.0) * 0.6
            elif r >= 5.5:
                raw_weight += (r - 5.0) * 0.2
            else:
                raw_weight -= (5.5 - r) * 0.7

    timestamps: list[datetime] = []
    if state:
        if watched:
            dt = _as_utc(state.get("last_watched_at"))
            if dt is not None:
                timestamps.append(dt)
        if rating is not None:
            dt = _as_utc(state.get("rated_at"))
            if dt is not None:
                timestamps.append(dt)
        if liked:
            dt = _as_utc(state.get("liked_at"))
            if dt is not None:
                timestamps.append(dt)
    if review:
        for key in ("updated_at", "created_at"):
            dt = _as_utc(review.get(key))
            if dt is not None:
                timestamps.append(dt)
    if not timestamps and state:
        dt = _as_utc(state.get("updated_at"))
        if dt is not None:
            timestamps.append(dt)

    latest_at = max(timestamps) if timestamps else None
    decay = _compute_recency_multiplier(latest_at, reference_now)
    return round(raw_weight * decay, 4), latest_at, True


def _build_item_contribution(
    *,
    state: dict[str, Any] | None,
    review: dict[str, Any] | None,
    feature: dict[str, Any] | None,
    reference_now: datetime,
) -> dict[str, Any] | None:
    weight, latest_at, engaged = _compute_item_signal_weight(state, review, reference_now)
    if not engaged:
        return None

    watched = bool(state and state.get("watched"))
    watch_count = int(state.get("watch_count", 0)) if (state and watched) else 0
    liked = bool(state and state.get("liked"))
    rating = state.get("rating") if state else None

    if feature is None:
        return {
            "weight": weight,
            "watched": watched,
            "rewatches": max(0, watch_count - 1),
            "liked": liked,
            "rating": rating,
            "has_review": review is not None,
            "has_features": False,
            "tags": [],
            "meta": {},
            "latest_at": latest_at.isoformat() if latest_at else None,
        }

    release_year = feature.get("release_year")
    decade = f"{(int(release_year) // 10) * 10}s" if isinstance(release_year, int) else None

    return {
        "weight": weight,
        "watched": watched,
        "rewatches": max(0, watch_count - 1),
        "liked": liked,
        "rating": rating,
        "has_review": review is not None,
        "has_features": True,
        "tags": list(feature.get("normalized_tags") or []),
        "meta": {
            "genres": [
                {"key": _slugify(g["name"]), "label": g["name"]}
                for g in (feature.get("genres") or [])
                if isinstance(g, dict) and g.get("name")
            ],
            "keywords": [
                {"key": _slugify(k), "label": k}
                for k in (feature.get("keyword_names") or [])[:12]
                if isinstance(k, str) and _slugify(k)
            ],
            "themes": [
                {"key": th, "label": th.replace("_", " ").title()}
                for th in (feature.get("themes") or [])
            ],
            "patterns": [
                {"key": pat, "label": pat.replace("_", " ").title()}
                for pat in (feature.get("storytelling_patterns") or [])
            ],
            "tone": [
                {"key": tn, "label": tn.replace("_", " ").title()}
                for tn in (feature.get("tone") or [])
            ],
            "directors": [
                {"person_id": d["id"], "name": d["name"]}
                for d in (feature.get("directors") or [])
                if isinstance(d, dict) and isinstance(d.get("id"), int) and d.get("name")
            ],
            "actors": [
                {"person_id": c["id"], "name": c["name"]}
                for c in (feature.get("cast") or [])[:5]
                if isinstance(c, dict) and isinstance(c.get("id"), int) and c.get("name")
            ],
            "language": feature.get("original_language"),
            "decade": decade,
        },
        "latest_at": latest_at.isoformat() if latest_at else None,
    }


def _rank_bucket(bucket: dict[str, dict[str, Any]], *, id_field: str = "key", name_field: str = "label", limit: int = 15) -> list[dict[str, Any]]:
    ranked = [
        {
            id_field: item[id_field],
            name_field: item[name_field],
            "score": round(item["score"], 4),
            "count": item["count"],
        }
        for item in bucket.values()
        if item["score"] > 0
    ]
    ranked.sort(key=lambda x: (-x["score"], -x["count"], str(x[name_field])))
    return ranked[:limit]


def _detect_evolving_interests(
    item_contributions: dict[str, dict[str, Any]],
    reference_now: datetime,
    *,
    recent_window_days: float = 30.0,
) -> dict[str, list[dict[str, Any]]]:
    """Detect rising interests by comparing recent interactions against older history."""
    ref = _as_utc(reference_now) or utc_now()
    buckets: dict[str, dict[str, dict[str, float]]] = {
        "genres": {},
        "themes": {},
        "directors": {},
        "actors": {},
        "patterns": {},
    }

    for contrib in item_contributions.values():
        if not contrib.get("has_features"):
            continue
        weight = float(contrib.get("weight", 0.0))
        if weight <= 0:
            continue
        latest_at = _as_utc(contrib.get("latest_at"))
        is_recent = True
        if latest_at is not None:
            age_days = max(0.0, (ref - latest_at).total_seconds() / 86400.0)
            is_recent = age_days <= recent_window_days

        meta = contrib.get("meta") or {}
        for field, key_f, label_f in (
            ("genres", "key", "label"),
            ("themes", "key", "label"),
            ("patterns", "key", "label"),
            ("directors", "person_id", "name"),
            ("actors", "person_id", "name"),
        ):
            for entry in meta.get(field) or []:
                k = str(entry[key_f])
                lbl = str(entry[label_f])
                rec = buckets[field].setdefault(k, {"label": lbl, "recent": 0.0, "older": 0.0})
                if is_recent:
                    rec["recent"] += weight
                else:
                    rec["older"] += weight

    rising: dict[str, list[dict[str, Any]]] = {}
    for field, entries in buckets.items():
        ranked = [
            {
                "key": k,
                "label": v["label"],
                "recent_score": round(v["recent"], 4),
                "older_score": round(v["older"], 4),
                "momentum": round(v["recent"] - 0.5 * v["older"], 4),
            }
            for k, v in entries.items()
            if v["recent"] > 0 and v["recent"] >= v["older"]
        ]
        ranked.sort(key=lambda x: (-x["momentum"], -x["recent_score"], x["label"]))
        rising[f"rising_{field}"] = ranked[:5]
    return rising


_MAX_ITEM_CONTRIBUTIONS = 800
_MAX_PROCESSED_EVENT_IDS = 500


def _empty_baseline() -> dict[str, Any]:
    return {
        "genres": {},
        "keywords": {},
        "themes": {},
        "patterns": {},
        "tones": {},
        "directors": {},
        "actors": {},
        "languages": {},
        "decades": {},
        "positive_prefs": {},
        "negative_prefs": {},
        "net_tags": {},
        "watched_count": 0,
        "rewatched_count": 0,
        "liked_count": 0,
        "rated_count": 0,
        "positive_ratings": 0,
        "negative_ratings": 0,
        "reviews_count": 0,
        "missing_features": 0,
        "total_signals": 0,
        "titles_engaged": 0,
    }


def _acc_bucket(
    bucket: dict[str, dict[str, Any]],
    key: Any,
    label: Any,
    weight: float,
    *,
    id_field: str = "key",
    name_field: str = "label",
) -> None:
    skey = str(key)
    entry = bucket.setdefault(skey, {id_field: key, name_field: label, "score": 0.0, "count": 0})
    entry["score"] += weight
    entry["count"] += 1


def _accumulate_contrib_into(acc: dict[str, Any], contrib: dict[str, Any]) -> None:
    """Fold one item_contribution into an accumulator dict deterministically."""
    weight = float(contrib.get("weight", 0.0))
    acc["titles_engaged"] += 1
    if contrib.get("watched"):
        acc["watched_count"] += 1
        acc["total_signals"] += 1
    rew = int(contrib.get("rewatches", 0))
    if rew > 0:
        acc["rewatched_count"] += rew
        acc["total_signals"] += rew
    if contrib.get("liked"):
        acc["liked_count"] += 1
        acc["total_signals"] += 1
    rating = contrib.get("rating")
    if isinstance(rating, (int, float)):
        acc["rated_count"] += 1
        acc["total_signals"] += 1
        if float(rating) >= 6.0:
            acc["positive_ratings"] += 1
        elif float(rating) <= 5.0:
            acc["negative_ratings"] += 1
    if contrib.get("has_review"):
        acc["reviews_count"] += 1
        acc["total_signals"] += 1

    if not contrib.get("has_features"):
        acc["missing_features"] += 1
        return

    for tag in contrib.get("tags") or []:
        acc["net_tags"][tag] = round(acc["net_tags"].get(tag, 0.0) + weight, 4)
        if weight > 0:
            acc["positive_prefs"][tag] = round(acc["positive_prefs"].get(tag, 0.0) + weight, 4)
        elif weight < 0:
            acc["negative_prefs"][tag] = round(acc["negative_prefs"].get(tag, 0.0) + abs(weight), 4)

    meta = contrib.get("meta") or {}
    for g in meta.get("genres") or []:
        _acc_bucket(acc["genres"], g["key"], g["label"], weight)
    for k in meta.get("keywords") or []:
        _acc_bucket(acc["keywords"], k["key"], k["label"], weight)
    for th in meta.get("themes") or []:
        _acc_bucket(acc["themes"], th["key"], th["label"], weight)
    for pat in meta.get("patterns") or []:
        _acc_bucket(acc["patterns"], pat["key"], pat["label"], weight)
    for tn in meta.get("tone") or []:
        _acc_bucket(acc["tones"], tn["key"], tn["label"], weight)
    for d in meta.get("directors") or []:
        _acc_bucket(acc["directors"], d["person_id"], d["name"], weight, id_field="person_id", name_field="name")
    for a in meta.get("actors") or []:
        _acc_bucket(acc["actors"], a["person_id"], a["name"], weight, id_field="person_id", name_field="name")
    if meta.get("language"):
        lang = meta["language"]
        entry = acc["languages"].setdefault(lang, {"language": lang, "score": 0.0, "count": 0})
        entry["score"] += weight
        entry["count"] += 1
    if meta.get("decade"):
        dec = meta["decade"]
        entry = acc["decades"].setdefault(dec, {"decade": dec, "score": 0.0, "count": 0})
        entry["score"] += weight
        entry["count"] += 1


def _subtract_bucket(bucket: dict[str, dict[str, Any]], key: Any, weight: float) -> bool:
    skey = str(key)
    entry = bucket.get(skey)
    if not isinstance(entry, dict):
        return False
    next_count = int(entry.get("count", 0)) - 1
    if next_count < 0:
        return False
    if next_count == 0:
        bucket.pop(skey, None)
    else:
        entry["count"] = next_count
        entry["score"] = round(float(entry.get("score", 0.0)) - weight, 4)
    return True


def _subtract_contrib_from(acc: dict[str, Any], contrib: dict[str, Any]) -> bool:
    """Reverse one historical contribution out of historical_baseline; return False on integrity mismatch."""
    weight = float(contrib.get("weight", 0.0))
    acc["titles_engaged"] -= 1
    if contrib.get("watched"):
        acc["watched_count"] -= 1
        acc["total_signals"] -= 1
    rew = int(contrib.get("rewatches", 0))
    if rew > 0:
        acc["rewatched_count"] -= rew
        acc["total_signals"] -= rew
    if contrib.get("liked"):
        acc["liked_count"] -= 1
        acc["total_signals"] -= 1
    rating = contrib.get("rating")
    if isinstance(rating, (int, float)):
        acc["rated_count"] -= 1
        acc["total_signals"] -= 1
        if float(rating) >= 6.0:
            acc["positive_ratings"] -= 1
        elif float(rating) <= 5.0:
            acc["negative_ratings"] -= 1
    if contrib.get("has_review"):
        acc["reviews_count"] -= 1
        acc["total_signals"] -= 1

    for count_key in (
        "titles_engaged",
        "watched_count",
        "rewatched_count",
        "liked_count",
        "rated_count",
        "positive_ratings",
        "negative_ratings",
        "reviews_count",
        "missing_features",
        "total_signals",
    ):
        if acc[count_key] < 0:
            return False

    if not contrib.get("has_features"):
        acc["missing_features"] -= 1
        return acc["missing_features"] >= 0

    for tag in contrib.get("tags") or []:
        next_net = round(acc["net_tags"].get(tag, 0.0) - weight, 4)
        if abs(next_net) < 1e-6:
            acc["net_tags"].pop(tag, None)
        else:
            acc["net_tags"][tag] = next_net
        if weight > 0:
            next_pos = round(acc["positive_prefs"].get(tag, 0.0) - weight, 4)
            if next_pos <= 1e-6:
                acc["positive_prefs"].pop(tag, None)
            else:
                acc["positive_prefs"][tag] = next_pos
        elif weight < 0:
            next_neg = round(acc["negative_prefs"].get(tag, 0.0) - abs(weight), 4)
            if next_neg <= 1e-6:
                acc["negative_prefs"].pop(tag, None)
            else:
                acc["negative_prefs"][tag] = next_neg

    meta = contrib.get("meta") or {}
    for g in meta.get("genres") or []:
        if not _subtract_bucket(acc["genres"], g["key"], weight):
            return False
    for k in meta.get("keywords") or []:
        if not _subtract_bucket(acc["keywords"], k["key"], weight):
            return False
    for th in meta.get("themes") or []:
        if not _subtract_bucket(acc["themes"], th["key"], weight):
            return False
    for pat in meta.get("patterns") or []:
        if not _subtract_bucket(acc["patterns"], pat["key"], weight):
            return False
    for tn in meta.get("tone") or []:
        if not _subtract_bucket(acc["tones"], tn["key"], weight):
            return False
    for d in meta.get("directors") or []:
        if not _subtract_bucket(acc["directors"], d["person_id"], weight):
            return False
    for a in meta.get("actors") or []:
        if not _subtract_bucket(acc["actors"], a["person_id"], weight):
            return False
    if meta.get("language"):
        lang = meta["language"]
        entry = acc["languages"].get(lang)
        if not isinstance(entry, dict) or int(entry.get("count", 0)) < 1:
            return False
        next_cnt = int(entry["count"]) - 1
        if next_cnt == 0:
            acc["languages"].pop(lang, None)
        else:
            entry["count"] = next_cnt
            entry["score"] = round(float(entry.get("score", 0.0)) - weight, 4)
    if meta.get("decade"):
        dec = meta["decade"]
        entry = acc["decades"].get(dec)
        if not isinstance(entry, dict) or int(entry.get("count", 0)) < 1:
            return False
        next_cnt = int(entry["count"]) - 1
        if next_cnt == 0:
            acc["decades"].pop(dec, None)
        else:
            entry["count"] = next_cnt
            entry["score"] = round(float(entry.get("score", 0.0)) - weight, 4)
    return True


def _clone_baseline(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = _empty_baseline()
    if not isinstance(raw, dict):
        return base
    for bkey in ("genres", "keywords", "themes", "patterns", "tones", "directors", "actors", "languages", "decades"):
        src = raw.get(bkey)
        if isinstance(src, dict):
            base[bkey] = {k: dict(v) for k, v in src.items() if isinstance(v, dict)}
    for pkey in ("positive_prefs", "negative_prefs", "net_tags"):
        src = raw.get(pkey)
        if isinstance(src, dict):
            base[pkey] = {k: float(v) for k, v in src.items()}
    for ckey in (
        "watched_count",
        "rewatched_count",
        "liked_count",
        "rated_count",
        "positive_ratings",
        "negative_ratings",
        "reviews_count",
        "missing_features",
        "total_signals",
        "titles_engaged",
    ):
        base[ckey] = int(raw.get(ckey, 0))
    return base


def _prune_with_evictions(
    item_contributions: dict[str, dict[str, Any]],
    historical_baseline: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any], dict[str, dict[str, Any]]]:
    """Bound item_contributions while folding evicted items into historical_baseline and returning evicted entries."""
    baseline = _clone_baseline(historical_baseline)
    if len(item_contributions) <= _MAX_ITEM_CONTRIBUTIONS:
        return item_contributions, baseline, {}
    ranked_keys = sorted(
        item_contributions.keys(),
        key=lambda k: (
            str(item_contributions[k].get("latest_at") or ""),
            abs(float(item_contributions[k].get("weight", 0.0))),
            k,
        ),
        reverse=True,
    )
    kept_keys = ranked_keys[:_MAX_ITEM_CONTRIBUTIONS]
    evicted_keys = ranked_keys[_MAX_ITEM_CONTRIBUTIONS:]
    evicted_dict: dict[str, dict[str, Any]] = {}
    for k in evicted_keys:
        _accumulate_contrib_into(baseline, item_contributions[k])
        evicted_dict[k] = item_contributions[k]
    return {k: item_contributions[k] for k in kept_keys}, baseline, evicted_dict


def _prune_item_contributions_with_baseline(
    item_contributions: dict[str, dict[str, Any]],
    historical_baseline: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Bound item_contributions while folding evicted items into historical_baseline without losing signal."""
    kept, baseline, _ = _prune_with_evictions(item_contributions, historical_baseline)
    return kept, baseline


def _build_profile_from_contributions(
    item_contributions: dict[str, dict[str, Any]],
    *,
    processed_event_ids: list[str],
    events_processed_count: int,
    reference_now: datetime,
    historical_baseline: dict[str, Any] | None = None,
    processed_event_watermark: datetime | None = None,
    processed_event_watermark_id: str | None = None,
    _evicted_out: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    bounded_contribs, updated_baseline, evicted = _prune_with_evictions(
        item_contributions, historical_baseline
    )
    if _evicted_out is not None:
        _evicted_out.update(evicted)
    acc = _clone_baseline(updated_baseline)
    for contrib in bounded_contribs.values():
        _accumulate_contrib_into(acc, contrib)

    titles_engaged = acc["titles_engaged"]
    titles_with_features = titles_engaged - acc["missing_features"]
    confidence = round(min(1.0, acc["total_signals"] / 15.0), 4) if titles_with_features > 0 else 0.0
    insufficient_history = titles_with_features == 0 or acc["total_signals"] < 3
    evolving_interests = _detect_evolving_interests(bounded_contribs, reference_now)

    lang_list = sorted(
        (
            {"language": v["language"], "score": round(v["score"], 4), "count": v["count"]}
            for v in acc["languages"].values()
            if v["score"] > 0
        ),
        key=lambda x: (-x["score"], -x["count"]),
    )[:10]

    decade_list = sorted(
        (
            {"decade": v["decade"], "score": round(v["score"], 4), "count": v["count"]}
            for v in acc["decades"].values()
            if v["score"] > 0
        ),
        key=lambda x: (-x["score"], -x["count"]),
    )[:10]

    return {
        "preferred_genres": _rank_bucket(acc["genres"]),
        "preferred_keywords": _rank_bucket(acc["keywords"]),
        "favourite_themes": _rank_bucket(acc["themes"]),
        "storytelling_patterns": _rank_bucket(acc["patterns"]),
        "preferred_tones": _rank_bucket(acc["tones"]),
        "favourite_directors": _rank_bucket(acc["directors"], id_field="person_id", name_field="name"),
        "favourite_actors": _rank_bucket(acc["actors"], id_field="person_id", name_field="name"),
        "language_preferences": lang_list,
        "decade_preferences": decade_list,
        "positive_preferences": acc["positive_prefs"],
        "negative_preferences": acc["negative_prefs"],
        "net_tag_scores": acc["net_tags"],
        "confidence": confidence,
        "insufficient_history": insufficient_history,
        "supporting_activity": {
            "titles_engaged": titles_engaged,
            "watched_count": acc["watched_count"],
            "rewatched_count": acc["rewatched_count"],
            "liked_count": acc["liked_count"],
            "rated_count": acc["rated_count"],
            "positive_ratings_count": acc["positive_ratings"],
            "negative_ratings_count": acc["negative_ratings"],
            "reviews_count": acc["reviews_count"],
            "events_processed": events_processed_count,
            "missing_features_count": acc["missing_features"],
            "total_signals": acc["total_signals"],
            "evolving_interests": evolving_interests,
        },
        "processed_event_ids": processed_event_ids[-_MAX_PROCESSED_EVENT_IDS:],
        "processed_event_watermark": processed_event_watermark,
        "processed_event_watermark_id": processed_event_watermark_id,
        "item_contributions": bounded_contribs,
        "historical_baseline": updated_baseline,
        "last_calculated_at": reference_now,
    }


def _deduplicate_events(raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate identical repeated activity events for the same title/type."""
    unique: list[dict[str, Any]] = []
    seen_non_rewatch: set[tuple[int, str, str]] = set()
    seen_rewatch: set[tuple[int, str, str, str]] = set()

    for ev in raw_events:
        tid = int(ev["tmdb_id"])
        mtype = str(ev["media_type"])
        etype = str(ev["event_type"])
        if etype == "detail_viewed" or etype.startswith("watchlist_"):
            continue
        if etype == "rewatched":
            ts = ev["occurred_at"].isoformat() if isinstance(ev.get("occurred_at"), datetime) else str(ev.get("occurred_at"))
            key = (tid, mtype, etype, ts)
            if key not in seen_rewatch:
                seen_rewatch.add(key)
                unique.append(ev)
        else:
            key3 = (tid, mtype, etype)
            if key3 not in seen_non_rewatch:
                seen_non_rewatch.add(key3)
                unique.append(ev)
    return unique


def _paginate_user_states(uid: str) -> list[dict[str, Any]]:
    all_states: list[dict[str, Any]] = []
    skip = 0
    while True:
        chunk = list_user_movie_states(uid, limit=200, skip=skip)
        if not chunk:
            break
        all_states.extend(chunk)
        if len(chunk) < 200:
            break
        skip += 200
    return all_states


def _paginate_reviews(uid: str) -> list[dict[str, Any]]:
    all_reviews: list[dict[str, Any]] = []
    skip = 0
    while True:
        chunk = list_reviews(user_id=uid, include_removed=False, limit=100, skip=skip)
        if not chunk:
            break
        all_reviews.extend(chunk)
        if len(chunk) < 100:
            break
        skip += 100
    return all_reviews


def _paginate_activity_events(uid: str) -> list[dict[str, Any]]:
    all_events: list[dict[str, Any]] = []
    skip = 0
    while True:
        chunk = list_activity_events(uid, limit=200, skip=skip)
        if not chunk:
            break
        all_events.extend(chunk)
        if len(chunk) < 200:
            break
        skip += 200
    return all_events


def _is_event_already_processed(
    event_id: str | None,
    processed_ids: list[str],
    watermark: datetime | None,
    watermark_id: str | None = None,
) -> bool:
    if not event_id:
        return False
    if event_id in processed_ids:
        return True
    wm = _as_utc(watermark)
    if wm is not None:
        try:
            from bson import ObjectId
            from app.extensions import mongo
            from app.models.activity_event_model import ACTIVITY_EVENTS_COLLECTION

            ev_doc = mongo.get_db()[ACTIVITY_EVENTS_COLLECTION].find_one(
                {"_id": ObjectId(event_id)},
                {"occurred_at": 1},
            )
            if ev_doc:
                occ = _as_utc(ev_doc.get("occurred_at"))
                if occ is not None:
                    if occ < wm:
                        return True
                    if occ == wm and (watermark_id is None or str(event_id) <= str(watermark_id)):
                        return True
        except Exception:
            pass
    return False


def _advance_watermark_for_evicted(
    evicted_id: str,
    watermark: datetime | None,
    watermark_id: str | None,
    reference_now: datetime,
) -> tuple[datetime | None, str | None]:
    try:
        from bson import ObjectId
        from app.extensions import mongo
        from app.models.activity_event_model import ACTIVITY_EVENTS_COLLECTION

        ev_doc = mongo.get_db()[ACTIVITY_EVENTS_COLLECTION].find_one(
            {"_id": ObjectId(evicted_id)}, {"occurred_at": 1}
        )
        if ev_doc and ev_doc.get("occurred_at"):
            ev_dt = _as_utc(ev_doc["occurred_at"])
            if ev_dt is not None and (watermark is None or ev_dt > watermark):
                return ev_dt, str(evicted_id)
            if ev_dt is not None and ev_dt == watermark:
                if watermark_id is None or str(evicted_id) > str(watermark_id):
                    return ev_dt, str(evicted_id)
    except Exception:
        pass
    if watermark is None:
        return reference_now, str(evicted_id)
    return watermark, watermark_id


def recalculate_taste_profile(
    user_id: Any,
    *,
    now: datetime | None = None,
    extract_missing_features: bool = True,
    max_feature_backfill: int = 15,
) -> dict[str, Any]:
    """Perform a full deterministic recalculation of a user's persistent taste profile."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    reference_now = _as_utc(now) or utc_now()

    states = _paginate_user_states(uid)
    reviews = _paginate_reviews(uid)
    raw_events = _paginate_activity_events(uid)
    deduped_events = _deduplicate_events(raw_events)

    state_map: dict[tuple[int, str], dict[str, Any]] = {
        (int(s["tmdb_id"]), s["media_type"]): s for s in states
    }
    review_map: dict[tuple[int, str], dict[str, Any]] = {
        (int(r["tmdb_id"]), r["media_type"]): r for r in reviews
    }

    candidate_keys = set(state_map.keys()) | set(review_map.keys())
    features_map = get_movie_features_batch(list(candidate_keys)) if candidate_keys else {}

    # Backfill missing movie_features for engaged titles (bounded per request to avoid blocking)
    if extract_missing_features and max_feature_backfill > 0:
        backfilled = 0
        for tid, mtype in sorted(candidate_keys):
            if backfilled >= max_feature_backfill:
                break
            if (tid, mtype) not in features_map:
                st = state_map.get((tid, mtype))
                rev = review_map.get((tid, mtype))
                is_engaged = bool(
                    rev is not None
                    or (
                        st is not None
                        and (
                            st.get("watched")
                            or st.get("liked")
                            or st.get("rating") is not None
                        )
                    )
                )
                if is_engaged:
                    extracted = _extract_feature_if_missing(tid, mtype)
                    if extracted is not None:
                        features_map[(tid, mtype)] = extracted
                        backfilled += 1

    item_contributions: dict[str, dict[str, Any]] = {}
    for tid, mtype in sorted(candidate_keys):
        contrib = _build_item_contribution(
            state=state_map.get((tid, mtype)),
            review=review_map.get((tid, mtype)),
            feature=features_map.get((tid, mtype)),
            reference_now=reference_now,
        )
        if contrib is not None:
            item_contributions[f"{mtype}:{tid}"] = contrib

    # list_activity_events returns newest-first; store oldest-first so [-_MAX_PROCESSED_EVENT_IDS:] always keeps newest
    processed_event_ids = [ev["id"] for ev in reversed(deduped_events)]
    watermark: datetime | None = None
    watermark_id: str | None = None
    if len(deduped_events) > _MAX_PROCESSED_EVENT_IDS:
        boundary_ev = deduped_events[_MAX_PROCESSED_EVENT_IDS]
        watermark = _as_utc(boundary_ev.get("occurred_at"))
        watermark_id = str(boundary_ev["id"]) if boundary_ev.get("id") else None

    evicted_out: dict[str, dict[str, Any]] = {}
    profile_data = _build_profile_from_contributions(
        item_contributions,
        processed_event_ids=processed_event_ids,
        events_processed_count=len(deduped_events),
        reference_now=reference_now,
        processed_event_watermark=watermark,
        processed_event_watermark_id=watermark_id,
        _evicted_out=evicted_out,
    )
    existing = get_taste_profile(uid)
    next_rev = (int(existing.get("revision", 0)) + 1) if existing else 1
    profile_data["revision"] = next_rev
    profile_data["ledger_pending"] = True
    saved = upsert_taste_profile(uid, profile_data=profile_data)
    replace_user_baseline_ledger(uid, evicted_out)
    cleared = clear_taste_profile_ledger_pending(uid, revision=saved["revision"])
    return cleared or saved


def apply_incremental_update(
    user_id: Any,
    *,
    tmdb_id: Any,
    media_type: Any = "movie",
    event_id: str | None = None,
    now: datetime | None = None,
    extract_missing_features: bool = False,
) -> dict[str, Any]:
    """
    Incrementally update a user's taste profile for one (tmdb_id, media_type) interaction.

    Prevents duplicate event contributions via event_id/watermark tracking, reverses folded
    historical baseline entries accurately via the contribution ledger, and retries
    optimistically on concurrent updates.
    """
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    mtype = validate_media_type(media_type, "media_type")
    reference_now = _as_utc(now) or utc_now()

    for attempt in range(3):
        existing = get_taste_profile(uid)
        if existing is None or existing.get("ledger_pending"):
            return recalculate_taste_profile(
                uid,
                now=reference_now,
                extract_missing_features=extract_missing_features,
            )

        processed_ids = list(existing.get("processed_event_ids") or [])
        watermark = _as_utc(existing.get("processed_event_watermark"))
        watermark_id = existing.get("processed_event_watermark_id")
        if _is_event_already_processed(event_id, processed_ids, watermark, watermark_id):
            return existing

        state = get_user_movie_state(uid, tid, mtype)
        review = get_active_user_review(uid, tid, mtype)
        feature = get_movie_feature(tid, mtype)
        if feature is None and extract_missing_features and (
            review is not None
            or (
                state is not None
                and (
                    state.get("watched")
                    or state.get("liked")
                    or state.get("rating") is not None
                )
            )
        ):
            feature = _extract_feature_if_missing(tid, mtype)

        item_contributions = dict(existing.get("item_contributions") or {})
        historical_baseline = _clone_baseline(existing.get("historical_baseline"))
        item_key = f"{mtype}:{tid}"
        delete_keys: list[tuple[str, int]] = []

        if item_key not in item_contributions and int(historical_baseline.get("titles_engaged", 0)) > 0:
            ledger_entry = get_taste_contribution(uid, tid, mtype)
            if ledger_entry is not None:
                if not _subtract_contrib_from(historical_baseline, ledger_entry["contribution"]):
                    return recalculate_taste_profile(
                        uid,
                        now=reference_now,
                        extract_missing_features=extract_missing_features,
                    )
                delete_keys.append((mtype, tid))
            else:
                expected_folded = int(historical_baseline.get("titles_engaged", 0))
                if count_taste_contributions(uid, in_baseline=True) != expected_folded:
                    return recalculate_taste_profile(
                        uid,
                        now=reference_now,
                        extract_missing_features=extract_missing_features,
                    )

        contrib = _build_item_contribution(
            state=state,
            review=review,
            feature=feature,
            reference_now=reference_now,
        )
        if contrib is not None:
            item_contributions[item_key] = contrib
        else:
            item_contributions.pop(item_key, None)

        prev_events_count = int((existing.get("supporting_activity") or {}).get("events_processed", 0))
        if event_id:
            processed_ids.append(event_id)
            prev_events_count += 1
            while len(processed_ids) > _MAX_PROCESSED_EVENT_IDS:
                evicted_id = processed_ids.pop(0)
                watermark, watermark_id = _advance_watermark_for_evicted(
                    evicted_id, watermark, watermark_id, reference_now
                )

        evicted_out: dict[str, dict[str, Any]] = {}
        profile_data = _build_profile_from_contributions(
            item_contributions,
            processed_event_ids=processed_ids,
            events_processed_count=prev_events_count,
            reference_now=reference_now,
            historical_baseline=historical_baseline,
            processed_event_watermark=watermark,
            processed_event_watermark_id=watermark_id,
            _evicted_out=evicted_out,
        )
        prev_rev = int(existing.get("revision", 0))
        has_ledger_delta = bool(evicted_out or delete_keys)
        profile_data["revision"] = prev_rev + 1
        profile_data["ledger_pending"] = has_ledger_delta

        try:
            saved = upsert_taste_profile(
                uid,
                profile_data=profile_data,
                expected_revision=prev_rev,
            )
        except DatabaseConnectionError as exc:
            if (exc.details or {}).get("conflict") and attempt < 2:
                continue
            raise

        if has_ledger_delta:
            apply_taste_contribution_ledger_delta(
                uid,
                upserts=evicted_out,
                delete_keys=delete_keys,
            )
            cleared = clear_taste_profile_ledger_pending(uid, revision=saved["revision"])
            return cleared or saved
        return saved

    return recalculate_taste_profile(
        uid,
        now=reference_now,
        extract_missing_features=extract_missing_features,
    )


def get_or_build_taste_profile(user_id: Any) -> dict[str, Any]:
    """Retrieve a user's persisted taste profile, calculating or repairing it if absent/dirty."""
    existing = get_taste_profile(user_id)
    if existing is not None and not existing.get("ledger_pending"):
        return existing
    return recalculate_taste_profile(user_id)
