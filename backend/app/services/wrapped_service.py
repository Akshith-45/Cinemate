"""CineMate Wrapped analytics and cinematic personality evolution service (Phase 5.1)."""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    REVIEWS_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    get_movie_features_batch,
    get_verdicts_by_ids,
)
from app.models.app_cache_model import get_shared_cache, invalidate_shared_cache, set_shared_cache
from app.models.recommendation_feedback_model import RECOMMENDATION_FEEDBACK_COLLECTION
from app.models.user_model import utc_now
from app.services import ai_gist_service
from app.utils.errors import AppError, ValidationError
from app.utils.validators import validate_iso_date, validate_number_range, validate_object_id

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 300
_WRAPPED_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()

_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTH_NAMES = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def invalidate_user_wrapped_cache(user_id: Any) -> None:
    """Clear cached Wrapped analytics for a user after activity or review changes."""
    uid_str = str(user_id)
    with _CACHE_LOCK:
        stale_keys = [k for k in _WRAPPED_CACHE if k[0] == uid_str]
        for k in stale_keys:
            _WRAPPED_CACHE.pop(k, None)
    invalidate_shared_cache(namespace="wrapped", owner_id=uid_str)


def _coerce_oid(user_id: Any) -> ObjectId:
    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_int_arg(value: Any, *, field_name: str, min_val: int, max_val: int) -> int:
    if isinstance(value, bool):
        raise ValidationError(message="Validation failed", errors={field_name: f"{field_name} must be an integer."})
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.isdigit():
            raise ValidationError(
                message="Validation failed",
                errors={field_name: f"{field_name} must be a valid integer."},
            )
        value = int(stripped)
    return int(validate_number_range(value, field_name=field_name, min_val=min_val, max_val=max_val, integer_only=True))


def resolve_period_window(
    *,
    period: Any = "year",
    year: Any = None,
    month: Any = None,
    start_date: Any = None,
    end_date: Any = None,
) -> dict[str, Any]:
    """Validate and resolve period boundaries in UTC plus the previous equivalent period."""
    now = utc_now()
    clean_period = str(period or "year").strip().lower()
    if clean_period not in {"year", "month", "custom"}:
        raise ValidationError(
            message="Validation failed",
            errors={"period": "period must be 'year', 'month', or 'custom'."},
        )

    if clean_period == "year":
        target_year = (
            _parse_int_arg(year, field_name="year", min_val=2000, max_val=now.year + 1)
            if year is not None and str(year).strip() != ""
            else now.year
        )
        start_dt = datetime(target_year, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_dt = datetime(target_year, 12, 31, 23, 59, 59, 999999, tzinfo=timezone.utc)
        prev_start = datetime(target_year - 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        prev_end = datetime(target_year - 1, 12, 31, 23, 59, 59, 999999, tzinfo=timezone.utc)
        label = f"{target_year} Wrapped"
        period_key = f"year:{target_year}"
    elif clean_period == "month":
        target_year = (
            _parse_int_arg(year, field_name="year", min_val=2000, max_val=now.year + 1)
            if year is not None and str(year).strip() != ""
            else now.year
        )
        target_month = (
            _parse_int_arg(month, field_name="month", min_val=1, max_val=12)
            if month is not None and str(month).strip() != ""
            else now.month
        )
        start_dt = datetime(target_year, target_month, 1, 0, 0, 0, tzinfo=timezone.utc)
        if target_month == 12:
            next_month = datetime(target_year + 1, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        else:
            next_month = datetime(target_year, target_month + 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        end_dt = next_month - timedelta(microseconds=1)

        prev_month = 12 if target_month == 1 else target_month - 1
        prev_year = target_year - 1 if target_month == 1 else target_year
        prev_start = datetime(prev_year, prev_month, 1, 0, 0, 0, tzinfo=timezone.utc)
        prev_end = start_dt - timedelta(microseconds=1)
        label = f"{_MONTH_NAMES[target_month]} {target_year} Wrapped"
        period_key = f"month:{target_year}-{target_month:02d}"
    else:
        if not start_date or not end_date:
            raise ValidationError(
                message="Validation failed",
                errors={"start_date": "start_date and end_date are required for custom period."},
            )
        s_day: date = validate_iso_date(start_date, "start_date")
        e_day: date = validate_iso_date(end_date, "end_date")
        if s_day > e_day:
            raise ValidationError(
                message="Validation failed",
                errors={"end_date": "end_date must be on or after start_date."},
            )
        span_days = (e_day - s_day).days + 1
        if span_days > 1826:
            raise ValidationError(
                message="Validation failed",
                errors={"end_date": "Custom date range cannot exceed 5 years."},
            )
        start_dt = datetime(s_day.year, s_day.month, s_day.day, 0, 0, 0, tzinfo=timezone.utc)
        end_dt = datetime(e_day.year, e_day.month, e_day.day, 23, 59, 59, 999999, tzinfo=timezone.utc)
        prev_end = start_dt - timedelta(microseconds=1)
        prev_start = start_dt - timedelta(days=span_days)
        label = f"{s_day.isoformat()} to {e_day.isoformat()}"
        period_key = f"custom:{s_day.isoformat()}:{e_day.isoformat()}"

    return {
        "period": clean_period,
        "period_key": period_key,
        "label": label,
        "start_dt": start_dt,
        "end_dt": end_dt,
        "prev_start": prev_start,
        "prev_end": prev_end,
    }


def _compute_longest_streak(watch_days: set[date]) -> int:
    if not watch_days:
        return 0
    sorted_days = sorted(watch_days)
    best = 1
    current = 1
    for idx in range(1, len(sorted_days)):
        if (sorted_days[idx] - sorted_days[idx - 1]).days == 1:
            current += 1
            if current > best:
                best = current
        else:
            current = 1
    return best


def _extract_genre_director_actor_for_events(
    events: list[dict[str, Any]],
    features_map: dict[tuple[int, str], dict[str, Any]],
) -> dict[str, Any]:
    genre_counts: Counter[str] = Counter()
    director_counts: Counter[str] = Counter()
    actor_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    decade_counts: Counter[str] = Counter()
    combo_counts: Counter[str] = Counter()
    unique_keys: set[tuple[int, str]] = set()

    for ev in events:
        key = (int(ev["tmdb_id"]), ev["media_type"])
        if key in unique_keys:
            continue
        unique_keys.add(key)
        feat = features_map.get(key) or {}
        if not feat:
            continue

        g_names = sorted(
            {
                str(g["name"]).strip()
                for g in (feat.get("genres") or [])
                if isinstance(g, dict) and g.get("name")
            }
        )
        for gname in g_names:
            genre_counts[gname] += 1
        for g1, g2 in combinations(g_names, 2):
            combo_counts[f"{g1} + {g2}"] += 1

        for d in feat.get("directors") or []:
            if isinstance(d, dict) and d.get("name"):
                director_counts[str(d["name"]).strip()] += 1
        for a in (feat.get("cast") or [])[:3]:
            if isinstance(a, dict) and a.get("name"):
                actor_counts[str(a["name"]).strip()] += 1

        lang = str(feat.get("original_language") or "").strip().upper()
        if lang:
            lang_counts[lang] += 1

        ry = feat.get("release_year")
        if isinstance(ry, int) and ry >= 1900:
            decade_counts[f"{(ry // 10) * 10}s"] += 1

    return {
        "unique_count": len(unique_keys),
        "genre_counts": genre_counts,
        "director_counts": director_counts,
        "actor_counts": actor_counts,
        "lang_counts": lang_counts,
        "decade_counts": decade_counts,
        "combo_counts": combo_counts,
    }


def _build_evolution_summary(
    current_stats: dict[str, Any],
    prev_stats: dict[str, Any],
    *,
    current_label: str,
) -> dict[str, Any]:
    curr_n = current_stats["unique_count"]
    prev_n = prev_stats["unique_count"]
    if curr_n < 3 or prev_n < 3:
        return {
            "insufficient_data": True,
            "summary": (
                "Not enough watch history across consecutive periods yet to compare how your taste evolved."
            ),
            "evidence": {
                "current_period_titles": curr_n,
                "previous_period_titles": prev_n,
                "minimum_required_per_period": 3,
            },
            "shifts": [],
        }

    shifts: list[dict[str, Any]] = []
    curr_genres = current_stats["genre_counts"]
    prev_genres = prev_stats["genre_counts"]

    # Genre share shifts
    for genre in set(curr_genres.keys()) | set(prev_genres.keys()):
        curr_share = curr_genres[genre] / curr_n
        prev_share = prev_genres[genre] / prev_n
        delta = round((curr_share - prev_share) * 100, 1)
        if abs(delta) >= 12.0 and (curr_genres[genre] >= 2 or prev_genres[genre] >= 2):
            direction = "increased" if delta > 0 else "decreased"
            shifts.append(
                {
                    "type": "genre_shift",
                    "label": genre,
                    "direction": direction,
                    "delta_pct": delta,
                    "description": (
                        f"{genre} share {direction} from {round(prev_share * 100)}% "
                        f"to {round(curr_share * 100)}% ({curr_genres[genre]} of {curr_n} titles)."
                    ),
                }
            )

    shifts.sort(key=lambda s: abs(s["delta_pct"]), reverse=True)
    shifts = shifts[:4]

    # New rising director
    new_directors = [
        (name, cnt)
        for name, cnt in current_stats["director_counts"].most_common(5)
        if cnt >= 2 and prev_stats["director_counts"].get(name, 0) == 0
    ]
    if new_directors:
        d_name, d_cnt = new_directors[0]
        shifts.append(
            {
                "type": "new_director",
                "label": d_name,
                "direction": "rising",
                "description": f"Explored {d_name} ({d_cnt} titles in {current_label}, up from 0 previously).",
            }
        )

    # International cinema share shift
    curr_intl = sum(cnt for lang, cnt in current_stats["lang_counts"].items() if lang != "EN")
    prev_intl = sum(cnt for lang, cnt in prev_stats["lang_counts"].items() if lang != "EN")
    curr_intl_pct = round((curr_intl / curr_n) * 100, 1)
    prev_intl_pct = round((prev_intl / prev_n) * 100, 1)
    if abs(curr_intl_pct - prev_intl_pct) >= 15.0:
        direction = "increased" if curr_intl_pct > prev_intl_pct else "decreased"
        shifts.append(
            {
                "type": "international_shift",
                "label": "Non-English Cinema",
                "direction": direction,
                "delta_pct": round(curr_intl_pct - prev_intl_pct, 1),
                "description": (
                    f"International (non-English) watching {direction} from "
                    f"{round(prev_intl_pct)}% to {round(curr_intl_pct)}%."
                ),
            }
        )

    summary_text = (
        shifts[0]["description"]
        if shifts
        else f"Your core preferences stayed remarkably consistent compared to the prior period ({curr_n} vs {prev_n} titles)."
    )
    return {
        "insufficient_data": False,
        "summary": summary_text,
        "evidence": {
            "current_period_titles": curr_n,
            "previous_period_titles": prev_n,
        },
        "shifts": shifts,
    }


def build_user_wrapped(
    user_id: Any,
    *,
    period: Any = "year",
    year: Any = None,
    month: Any = None,
    start_date: Any = None,
    end_date: Any = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Compute a user's period-scoped CineMate Wrapped recap from actual activity records."""
    uid = _coerce_oid(user_id)
    window = resolve_period_window(
        period=period,
        year=year,
        month=month,
        start_date=start_date,
        end_date=end_date,
    )
    cache_key = (str(uid), window["period_key"])
    shared_key = f"wrapped:{uid}:{window['period_key']}"

    if not force_refresh:
        with _CACHE_LOCK:
            cached = _WRAPPED_CACHE.get(cache_key)
            if cached and cached[0] > time.time():
                return cached[1]
        shared_hit = get_shared_cache(shared_key)
        if shared_hit is not None:
            with _CACHE_LOCK:
                _WRAPPED_CACHE[cache_key] = (time.time() + _CACHE_TTL_SECONDS, shared_hit)
            return shared_hit

    try:
        db = mongo.get_db()
        events = list(
            db[ACTIVITY_EVENTS_COLLECTION]
            .find(
                {
                    "user_id": uid,
                    "event_type": {"$in": ["watched", "rewatched"]},
                    "occurred_at": {"$gte": window["start_dt"], "$lte": window["end_dt"]},
                }
            )
            .sort([("occurred_at", ASCENDING)])
        )
        prev_events = list(
            db[ACTIVITY_EVENTS_COLLECTION]
            .find(
                {
                    "user_id": uid,
                    "event_type": {"$in": ["watched", "rewatched"]},
                    "occurred_at": {"$gte": window["prev_start"], "$lte": window["prev_end"]},
                }
            )
            .sort([("occurred_at", ASCENDING)])
        )

        # Deduplicate repeated identical watched events (e.g. if toggled off/on)
        unique_movies: set[int] = set()
        unique_tv: set[int] = set()
        seen_initial_watches: set[tuple[int, str]] = set()
        rewatch_counts: Counter[tuple[int, str]] = Counter()
        month_counts: Counter[int] = Counter()
        weekday_counts: Counter[int] = Counter()
        watch_days: set[date] = set()
        total_watch_events = 0
        total_rewatches = 0

        for ev in events:
            tid = int(ev["tmdb_id"])
            mtype = ev["media_type"]
            etype = ev["event_type"]
            dt = _as_utc(ev["occurred_at"])

            if etype == "watched":
                if (tid, mtype) in seen_initial_watches:
                    # Skip duplicate initial watched event in the same period
                    continue
                seen_initial_watches.add((tid, mtype))
            elif etype == "rewatched":
                total_rewatches += 1
                rewatch_counts[(tid, mtype)] += 1

            total_watch_events += 1
            if mtype == "tv":
                unique_tv.add(tid)
            else:
                unique_movies.add(tid)

            month_counts[dt.month] += 1
            weekday_counts[dt.weekday()] += 1
            watch_days.add(dt.date())

        all_keys = list(
            {(int(ev["tmdb_id"]), ev["media_type"]) for ev in events}
            | {(int(ev["tmdb_id"]), ev["media_type"]) for ev in prev_events}
        )
        features_map = get_movie_features_batch(all_keys) if all_keys else {}

        # Load snapshots for fallback title/poster metadata if features are missing
        snapshots_map: dict[tuple[int, str], dict[str, Any]] = {}
        if all_keys:
            for st in db[USER_MOVIE_STATES_COLLECTION].find(
                {"user_id": uid},
                {"tmdb_id": 1, "media_type": 1, "movie_snapshot": 1},
            ):
                snapshots_map[(int(st["tmdb_id"]), st["media_type"])] = st.get("movie_snapshot") or {}

        curr_pref = _extract_genre_director_actor_for_events(events, features_map)
        prev_pref = _extract_genre_director_actor_for_events(prev_events, features_map)

        # Reviews & verdicts in period
        reviews = list(
            db[REVIEWS_COLLECTION].find(
                {
                    "user_id": uid,
                    "status": "active",
                    "created_at": {"$gte": window["start_dt"], "$lte": window["end_dt"]},
                }
            )
        )
        verdict_ids = [r["verdict_id"] for r in reviews if r.get("verdict_id")]
        verdicts_meta = get_verdicts_by_ids(verdict_ids) if verdict_ids else {}
        verdict_counter: Counter[str] = Counter()
        for r in reviews:
            vid = r.get("verdict_id")
            if not vid:
                continue
            v_info = verdicts_meta.get(vid)
            label = v_info["name"] if v_info else vid
            verdict_counter[label] += 1

        # Recommendation feedback vs watching in period
        rec_feedback_total = db[RECOMMENDATION_FEEDBACK_COLLECTION].count_documents(
            {
                "user_id": uid,
                "updated_at": {"$gte": window["start_dt"], "$lte": window["end_dt"]},
            }
        )
        rec_liked_watched = db[RECOMMENDATION_FEEDBACK_COLLECTION].count_documents(
            {
                "user_id": uid,
                "feedback_type": {"$in": ["liked", "already_watched"]},
                "updated_at": {"$gte": window["start_dt"], "$lte": window["end_dt"]},
            }
        )

        # Most revisited title
        most_revisited = None
        if rewatch_counts:
            top_key, top_rewatches = rewatch_counts.most_common(1)[0]
            feat = features_map.get(top_key) or {}
            snap = snapshots_map.get(top_key) or {}
            most_revisited = {
                "tmdb_id": top_key[0],
                "media_type": top_key[1],
                "title": feat.get("title") or snap.get("title") or f"TMDB #{top_key[0]}",
                "poster_path": feat.get("poster_path") or snap.get("poster_path"),
                "rewatches": top_rewatches,
            }

        # Poster showcase from period watches
        featured_posters: list[dict[str, Any]] = []
        seen_posters: set[tuple[int, str]] = set()
        for ev in reversed(events):
            k = (int(ev["tmdb_id"]), ev["media_type"])
            if k in seen_posters:
                continue
            feat = features_map.get(k) or {}
            snap = snapshots_map.get(k) or {}
            poster = feat.get("poster_path") or snap.get("poster_path")
            title = feat.get("title") or snap.get("title")
            if poster and title:
                seen_posters.add(k)
                featured_posters.append(
                    {"tmdb_id": k[0], "media_type": k[1], "title": title, "poster_path": poster}
                )
            if len(featured_posters) >= 6:
                break

        most_active_month = None
        if month_counts:
            m_num, m_cnt = month_counts.most_common(1)[0]
            most_active_month = {"month": _MONTH_NAMES[m_num], "watch_events": m_cnt}

        most_active_day = None
        if weekday_counts:
            d_idx, d_cnt = weekday_counts.most_common(1)[0]
            most_active_day = {"day": _DAY_NAMES[d_idx], "watch_events": d_cnt}

        total_unique = len(unique_movies) + len(unique_tv)
        has_sufficient_activity = total_unique > 0
        gist_doc = ai_gist_service.get_or_generate_gist(uid, force_regenerate=False)
        gist_inner = (
            gist_doc.get("gist")
            if isinstance(gist_doc, dict) and isinstance(gist_doc.get("gist"), dict)
            else (gist_doc if isinstance(gist_doc, dict) else {})
        )
        personality_title = str(gist_inner.get("title") or gist_inner.get("headline") or "").strip()
        personality_punchline = str(
            gist_inner.get("punchline") or gist_inner.get("verdict_line") or ""
        ).strip()
        personality_allegations = list(
            gist_inner.get("allegations") or gist_inner.get("observations") or []
        )[:3]
        evolution = _build_evolution_summary(
            curr_pref, prev_pref, current_label=window["label"]
        )

        result: dict[str, Any] = {
            "period": {
                "type": window["period"],
                "label": window["label"],
                "start_date": window["start_dt"].date().isoformat(),
                "end_date": window["end_dt"].date().isoformat(),
            },
            "insufficient_data": not has_sufficient_activity,
            "viewing_stats": {
                "unique_movies_watched": len(unique_movies),
                "unique_tv_watched": len(unique_tv),
                "total_unique_titles": total_unique,
                "total_watch_events": total_watch_events,
                "total_rewatches": total_rewatches,
                "most_active_month": most_active_month,
                "most_active_day_of_week": most_active_day,
                "longest_streak_days": _compute_longest_streak(watch_days),
            },
            "preferences": {
                "top_genres": [
                    {"name": name, "count": cnt}
                    for name, cnt in curr_pref["genre_counts"].most_common(6)
                ],
                "top_genre_combinations": [
                    {"combination": name, "count": cnt}
                    for name, cnt in curr_pref["combo_counts"].most_common(3)
                ],
                "favourite_directors": [
                    {"name": name, "count": cnt}
                    for name, cnt in curr_pref["director_counts"].most_common(5)
                ],
                "favourite_actors": [
                    {"name": name, "count": cnt}
                    for name, cnt in curr_pref["actor_counts"].most_common(5)
                ],
                "top_languages": [
                    {"language": lang, "count": cnt}
                    for lang, cnt in curr_pref["lang_counts"].most_common(5)
                ],
                "favourite_decades": [
                    {"decade": dec, "count": cnt}
                    for dec, cnt in curr_pref["decade_counts"].most_common(5)
                ],
            },
            "behaviour": {
                "reviews_count": len(reviews),
                "most_frequent_verdict": (
                    {"name": verdict_counter.most_common(1)[0][0], "count": verdict_counter.most_common(1)[0][1]}
                    if verdict_counter
                    else None
                ),
                "verdict_distribution": [
                    {"name": name, "count": cnt} for name, cnt in verdict_counter.most_common()
                ],
                "most_revisited": most_revisited,
                "most_explored_genre": (
                    curr_pref["genre_counts"].most_common(1)[0][0]
                    if curr_pref["genre_counts"]
                    else None
                ),
                "recommendation_discovery": {
                    "feedback_count": int(rec_feedback_total),
                    "positive_or_watched_count": int(rec_liked_watched),
                },
            },
            "personality": {
                "scope": "lifetime",
                "scope_label": "Overall RAID Personality (All-Time)",
                "title": personality_title,
                "punchline": personality_punchline,
                "allegations": personality_allegations,
                "confidence": float((gist_doc or {}).get("confidence", 0.0)),
                "insufficient_activity": bool((gist_doc or {}).get("insufficient_activity", True)),
            },
            "evolution": evolution,
            "featured_posters": featured_posters,
            "definitions": {
                "unique_titles": "Distinct (media_type, tmdb_id) titles with at least one completed watch event in the period.",
                "rewatches": "Completed rewatch events logged in the period (watchlist additions are excluded).",
                "longest_streak_days": "Maximum consecutive UTC calendar days with at least one watch or rewatch event.",
            },
        }

        with _CACHE_LOCK:
            _WRAPPED_CACHE[cache_key] = (time.time() + _CACHE_TTL_SECONDS, result)
        set_shared_cache(
            shared_key,
            result,
            ttl_seconds=_CACHE_TTL_SECONDS,
            namespace="wrapped",
            owner_id=str(uid),
        )
        return result
    except ValidationError:
        raise
    except PyMongoError as exc:
        logger.warning("Failed to build CineMate Wrapped", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to calculate RAID Wrapped right now.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
