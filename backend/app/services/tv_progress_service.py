"""TV episode, season, show completion, and Continue Watching service."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.models.tv_progress_model import (
    list_show_episode_progress,
    list_user_watched_episodes,
    upsert_episode_progress,
)
from app.models.user_model import utc_now
from app.models.user_movie_state_model import get_user_movie_state, upsert_user_movie_state
from app.services import tmdb_service
from app.utils.errors import AppError, ValidationError
from app.utils.validators import validate_object_id, validate_tmdb_id


def _is_date_released(raw_date: Any, *, today: date | None = None) -> bool:
    if not isinstance(raw_date, str) or not raw_date.strip():
        return True
    trimmed = raw_date.strip()[:10]
    try:
        parsed = date.fromisoformat(trimmed)
    except ValueError:
        return True
    ref_today = today or utc_now().date()
    return parsed <= ref_today


def _safe_tv_details(tmdb_id: int) -> dict[str, Any] | None:
    try:
        return tmdb_service.get_tv_details(tmdb_id)
    except AppError:
        return None


def _safe_season_details(tmdb_id: int, season_number: int) -> dict[str, Any] | None:
    try:
        return tmdb_service.get_tv_season_details(tmdb_id, season_number)
    except AppError:
        return None


def _build_show_snapshot(tmdb_id: int, tv_details: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(tv_details, dict):
        return {}
    first_air = str(tv_details.get("first_air_date") or "")[:4]
    release_year = int(first_air) if first_air.isdigit() else None
    raw_genres = tv_details.get("genres") or []
    genre_ids = [
        int(g["id"])
        for g in raw_genres
        if isinstance(g, dict) and g.get("id") is not None
    ][:6]
    snap: dict[str, Any] = {
        "title": str(tv_details.get("name") or tv_details.get("title") or "").strip(),
        "poster_path": tv_details.get("poster_path"),
    }
    if release_year is not None:
        snap["release_year"] = release_year
    if genre_ids:
        snap["genre_ids"] = genre_ids
    return snap


def _compute_show_progress_payload(
    user_id: Any,
    tmdb_id: int,
    *,
    tv_details: dict[str, Any] | None = None,
    season_cache: dict[int, dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    rows = list_show_episode_progress(user_id, tmdb_id)
    watched_by_season: dict[int, set[int]] = {}
    for row in rows:
        if row.get("watched"):
            snum = int(row["season_number"])
            enum = int(row["episode_number"])
            watched_by_season.setdefault(snum, set()).add(enum)

    details = tv_details if tv_details is not None else _safe_tv_details(tmdb_id)
    show_status = str((details or {}).get("status") or "")
    today = utc_now().date()

    raw_seasons = list((details or {}).get("seasons") or [])
    season_numbers_from_details = {
        int(s["season_number"]): s
        for s in raw_seasons
        if isinstance(s, dict) and s.get("season_number") is not None
    }
    all_season_nums = sorted(set(season_numbers_from_details.keys()) | set(watched_by_season.keys()))

    seasons_summary: list[dict[str, Any]] = []
    regular_watched_count = 0
    specials_watched_count = len(watched_by_season.get(0, set()))
    total_released_regular = 0
    all_regular_seasons_complete = True
    has_regular_season = False
    next_episode: dict[str, Any] | None = None

    for snum in all_season_nums:
        is_special = snum == 0
        watched_eps = sorted(watched_by_season.get(snum, set()))
        s_meta = season_numbers_from_details.get(snum) or {}
        s_details = (season_cache or {}).get(snum)
        if s_details is None and not is_special and details is not None:
            s_details = _safe_season_details(tmdb_id, snum)

        released_eps: list[dict[str, Any]] = []
        if isinstance(s_details, dict) and isinstance(s_details.get("episodes"), list):
            for ep in s_details["episodes"]:
                if not isinstance(ep, dict) or ep.get("episode_number") is None:
                    continue
                if _is_date_released(ep.get("air_date"), today=today):
                    released_eps.append(ep)
            total_released = len(released_eps)
        else:
            air_date = s_meta.get("air_date")
            ep_count = int(s_meta.get("episode_count") or 0)
            total_released = ep_count if _is_date_released(air_date, today=today) else 0

        watched_count_in_season = len(watched_eps)
        completed = total_released > 0 and watched_count_in_season >= total_released

        if not is_special:
            has_regular_season = True
            regular_watched_count += watched_count_in_season
            total_released_regular += total_released
            if total_released > 0 and not completed:
                all_regular_seasons_complete = False
            if next_episode is None and released_eps:
                watched_set = watched_by_season.get(snum, set())
                for ep in sorted(released_eps, key=lambda x: int(x["episode_number"])):
                    enum = int(ep["episode_number"])
                    if enum not in watched_set:
                        next_episode = {
                            "season_number": snum,
                            "episode_number": enum,
                            "name": str(ep.get("name") or f"Episode {enum}"),
                            "air_date": str(ep.get("air_date") or "")[:10],
                        }
                        break

        seasons_summary.append(
            {
                "season_number": snum,
                "is_special": is_special,
                "watched_count": watched_count_in_season,
                "total_released": total_released,
                "completed": completed,
                "watched_episodes": watched_eps,
            }
        )

    show_completed = (
        has_regular_season
        and total_released_regular > 0
        and regular_watched_count >= total_released_regular
        and all_regular_seasons_complete
    )

    return {
        "tmdb_id": tmdb_id,
        "media_type": "tv",
        "show_status": show_status,
        "episodes_watched_count": regular_watched_count,
        "specials_watched_count": specials_watched_count,
        "total_released_episodes": total_released_regular,
        "show_completed": show_completed,
        "next_episode": None if show_completed else next_episode,
        "seasons": seasons_summary,
        "watched_episodes_by_season": {
            str(s["season_number"]): s["watched_episodes"] for s in seasons_summary
        },
    }


def get_tv_show_progress(user_id: Any, tmdb_id: Any) -> dict[str, Any]:
    uid = validate_object_id(str(user_id), "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    return _compute_show_progress_payload(uid, tid)


def mark_episode_watched(
    user_id: Any,
    tmdb_id: Any,
    season_number: Any,
    episode_number: Any,
    *,
    rewatch: bool = False,
) -> dict[str, Any]:
    uid = validate_object_id(str(user_id), "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    try:
        snum = int(season_number)
        enum = int(episode_number)
    except (TypeError, ValueError) as exc:
        raise ValidationError(message="Season and episode numbers must be integers.") from exc
    if snum < 0 or enum < 1:
        raise ValidationError(message="Invalid season or episode number.")

    tv_details = _safe_tv_details(tid)
    season_details = _safe_season_details(tid, snum)
    episode_name = ""
    air_date = ""

    if isinstance(season_details, dict) and isinstance(season_details.get("episodes"), list):
        matched = next(
            (
                ep
                for ep in season_details["episodes"]
                if isinstance(ep, dict) and int(ep.get("episode_number") or -1) == enum
            ),
            None,
        )
        if matched is not None:
            episode_name = str(matched.get("name") or "")
            air_date = str(matched.get("air_date") or "")[:10]
            if not _is_date_released(air_date):
                raise ValidationError(
                    message=f"Episode S{snum:02d}E{enum:02d} has not aired yet.",
                    errors={"air_date": "Unreleased episodes cannot be marked watched."},
                )

    snapshot = _build_show_snapshot(tid, tv_details)
    ep_record = upsert_episode_progress(
        uid,
        tid,
        snum,
        enum,
        watched=True,
        rewatch=bool(rewatch),
        episode_name=episode_name,
        air_date=air_date,
        show_snapshot=snapshot,
    )

    progress = _compute_show_progress_payload(
        uid,
        tid,
        tv_details=tv_details,
        season_cache={snum: season_details},
    )

    # Only mark the show watched in user_movie_states when ALL released regular episodes are completed.
    if progress["show_completed"]:
        existing_state = get_user_movie_state(uid, tid, "tv")
        if not (existing_state and existing_state.get("watched")):
            now = utc_now()
            upsert_user_movie_state(
                uid,
                tid,
                media_type="tv",
                updates={
                    "watched": True,
                    "watch_count": max(1, int((existing_state or {}).get("watch_count") or 0)),
                    "first_watched_at": (existing_state or {}).get("first_watched_at") or now,
                    "last_watched_at": now,
                    "in_watchlist": False,
                    "watchlist_added_at": None,
                    **({"movie_snapshot": snapshot} if snapshot else {}),
                },
            )

    return {"episode": ep_record, "progress": progress}


def unmark_episode_watched(
    user_id: Any,
    tmdb_id: Any,
    season_number: Any,
    episode_number: Any,
) -> dict[str, Any]:
    uid = validate_object_id(str(user_id), "user_id")
    tid = validate_tmdb_id(tmdb_id, "tmdb_id")
    try:
        snum = int(season_number)
        enum = int(episode_number)
    except (TypeError, ValueError) as exc:
        raise ValidationError(message="Season and episode numbers must be integers.") from exc

    ep_record = upsert_episode_progress(uid, tid, snum, enum, watched=False)
    progress = _compute_show_progress_payload(uid, tid)
    return {"episode": ep_record, "progress": progress}


def get_continue_watching(user_id: Any, *, limit: int = 12) -> dict[str, Any]:
    """Return in-progress TV shows with their next unwatched released episode."""
    uid = validate_object_id(str(user_id), "user_id")
    safe_limit = max(1, min(24, int(limit)))
    watched_rows = list_user_watched_episodes(uid, limit=500)

    latest_by_show: dict[int, dict[str, Any]] = {}
    for row in watched_rows:
        tid = int(row["tmdb_id"])
        if tid not in latest_by_show:
            latest_by_show[tid] = row

    items: list[dict[str, Any]] = []
    for tid, latest in latest_by_show.items():
        if len(items) >= safe_limit:
            break
        progress = _compute_show_progress_payload(uid, tid)
        if progress["show_completed"] or not progress.get("next_episode"):
            continue
        snap = latest.get("show_snapshot") or {}
        items.append(
            {
                "tmdb_id": tid,
                "media_type": "tv",
                "title": str(snap.get("title") or f"TV #{tid}"),
                "poster_path": snap.get("poster_path"),
                "last_watched_at": latest.get("last_watched_at"),
                "episodes_watched_count": progress["episodes_watched_count"],
                "total_released_episodes": progress["total_released_episodes"],
                "next_episode": progress["next_episode"],
            }
        )

    return {"items": items, "total": len(items)}
