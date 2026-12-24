"""Content-type-aware People filmography classification and ranking service."""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

# TMDB genre IDs relevant to filmography classification
_DOCUMENTARY_GENRE_ID = 99
_TALK_GENRE_ID = 10767
_NEWS_GENRE_ID = 10763
_REALITY_GENRE_ID = 10764
_SCRIPTED_TV_GENRE_IDS: frozenset[int] = frozenset({18, 35, 80, 9648, 10759, 10765, 10768, 16})

_AWARD_OR_MISC_RE = re.compile(
    r"\b("
    r"academy awards?|oscars?|golden globes?|emmy awards?|emmys?|bafta|"
    r"sag awards?|screen actors guild|tony awards?|grammy awards?|grammys?|"
    r"critics'? choice|mtv movie|people'?s choice|independent spirit awards?|"
    r"award ceremony|red carpet|live from the red carpet|anniversary special|"
    r"tribute to|celebration of|telethon|roast of"
    r")\b",
    re.IGNORECASE,
)

_TALK_OR_INTERVIEW_RE = re.compile(
    r"\b("
    r"tonight show|late show|late night|late late show|"
    r"jimmy kimmel|jimmy fallon|stephen colbert|seth meyers|james corden|"
    r"graham norton|conan|ellen degeneres|jonathan ross|david letterman|"
    r"jay leno|arsenio hall|daily show|colbert report|saturday night live|"
    r"good morning america|today show|the view|live with|hot ones|"
    r"actors on actors|inside the actors studio|off camera|"
    r"talk show|late-night|podcast|roundtable|q\s*&\s*a|"
    r"interview with|in conversation with|making of|behind the scenes"
    r")\b",
    re.IGNORECASE,
)

_DOCUMENTARY_TITLE_RE = re.compile(
    r"\b(documentary|docuseries|the story of|the making of)\b",
    re.IGNORECASE,
)

_SELF_OR_GUEST_CHAR_RE = re.compile(
    r"^(self|himself|herself|themselves)(\s*[-–—(/].*)?$|^\s*(guest|host|panelist|presenter|correspondent)\s*$",
    re.IGNORECASE,
)

_ARCHIVE_OR_UNCREDITED_RE = re.compile(
    r"\b(archive footage|archival footage|uncredited)\b",
    re.IGNORECASE,
)


def _normalize_genre_ids(entry: dict[str, Any]) -> set[int]:
    raw = entry.get("genre_ids")
    if not isinstance(raw, list):
        return set()
    result: set[int] = set()
    for g in raw:
        if isinstance(g, int) and not isinstance(g, bool):
            result.add(g)
    return result


def classify_credit_tier(entry: dict[str, Any]) -> int:
    """Classify a TMDB combined_credits entry into 5 ordered tiers (0 = highest priority).

    0: Feature films
    1: Genuine scripted TV series
    2: Relevant documentaries and other genuine productions
    3: Talk shows, interviews, late-night programmes, and guest appearances
    4: Award ceremonies and miscellaneous appearances
    """
    media_type = "tv" if entry.get("media_type") == "tv" else "movie"
    title = str(entry.get("title") or entry.get("name") or entry.get("original_title") or entry.get("original_name") or "").strip()
    character = str(entry.get("character") or "").strip()
    genres = _normalize_genre_ids(entry)

    # Tier 4: Award ceremonies, red carpets, archive-footage-only miscellaneous appearances
    if _AWARD_OR_MISC_RE.search(title):
        return 4
    if character and "archive footage" in character.lower():
        return 4

    # Tier 3: Talk shows, news, interviews, late-night programmes
    if _TALK_GENRE_ID in genres or _NEWS_GENRE_ID in genres:
        return 3
    if _TALK_OR_INTERVIEW_RE.search(title):
        return 3
    if media_type == "tv" and character and _SELF_OR_GUEST_CHAR_RE.match(character):
        if _DOCUMENTARY_GENRE_ID in genres:
            return 2
        if _REALITY_GENRE_ID in genres or not (genres & _SCRIPTED_TV_GENRE_IDS):
            return 3

    # Tier 2: Documentaries and other non-fiction productions
    if _DOCUMENTARY_GENRE_ID in genres or _DOCUMENTARY_TITLE_RE.search(title):
        return 2

    # Tier 0 vs Tier 1: Feature films vs genuine scripted TV series
    if media_type == "movie":
        return 0
    return 1


def _within_tier_score(entry: dict[str, Any], *, is_directing: bool = False) -> float:
    """Compute a deterministic relevance score within a content-type tier."""
    vote_count = max(0, int(entry.get("vote_count") or 0))
    popularity = max(0.0, float(entry.get("popularity") or 0.0))
    episode_count = max(0, int(entry.get("episode_count") or 0))
    character = str(entry.get("character") or "").strip()

    score = math.log1p(vote_count) * 1.45 + math.log1p(popularity) * 0.7
    if vote_count >= 50:
        score += 1.0

    if not is_directing:
        raw_order = entry.get("order")
        if isinstance(raw_order, (int, float)) and not isinstance(raw_order, bool) and raw_order >= 0:
            if raw_order <= 2:
                score += 3.0
            elif raw_order <= 5:
                score += 2.0
            elif raw_order <= 10:
                score += 1.0
            elif raw_order <= 20:
                score += 0.3

        if entry.get("media_type") == "tv" and episode_count > 0:
            score += min(3.0, math.log1p(episode_count) * 0.65)

        if character and _ARCHIVE_OR_UNCREDITED_RE.search(character):
            score -= 1.5
        if character and _SELF_OR_GUEST_CHAR_RE.match(character):
            score -= 0.8

    return score


def _credit_sort_key(
    entry: dict[str, Any],
    *,
    is_directing: bool = False,
    prefer_directed: bool = False,
) -> tuple[int, int, float, str, int]:
    """Return a descending-compatible sort key (lower tuple = ranked higher)."""
    tier = classify_credit_tier(entry)
    score = _within_tier_score(entry, is_directing=is_directing)
    director_boost = 0 if (prefer_directed and entry.get("_is_director")) else 1
    rel_date = str(entry.get("release_date") or entry.get("first_air_date") or "").strip()[:10]
    item_id = int(entry.get("id") or 0)
    # Sort ascending on tuple: lowest tier first, optional director priority, highest score, newest date, lowest id
    return (tier, director_boost, -score, "" if not rel_date else f"-{rel_date}", item_id)


def _rank_key(
    entry: dict[str, Any],
    *,
    is_directing: bool = False,
    prefer_directed: bool = False,
) -> tuple[int, int, float, int, int]:
    tier = classify_credit_tier(entry)
    score = _within_tier_score(entry, is_directing=is_directing)
    director_boost = 0 if (prefer_directed and entry.get("_is_director")) else 1
    rel_date = str(entry.get("release_date") or entry.get("first_air_date") or "").strip()[:10]
    date_int = int(rel_date.replace("-", "")) if len(rel_date) == 10 and rel_date.replace("-", "").isdigit() else 0
    item_id = int(entry.get("id") or 0)
    return (tier, director_boost, -round(score, 6), -date_int, item_id)


def _dedup_credits(
    entries: list[dict[str, Any]],
    *,
    require_director: bool = False,
) -> list[dict[str, Any]]:
    best_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        if require_director:
            job = str(entry.get("job") or "").strip().lower()
            dept = str(entry.get("department") or "").strip().lower()
            if job != "director" or (dept and dept != "directing"):
                continue
        mtype = "tv" if entry.get("media_type") == "tv" else "movie"
        key = (mtype, int(entry["id"]))
        candidate = dict(entry)
        if require_director:
            candidate["_is_director"] = True
        existing = best_by_key.get(key)
        if existing is None or _rank_key(candidate, is_directing=require_director) < _rank_key(
            existing, is_directing=require_director
        ):
            best_by_key[key] = candidate

    cleaned = list(best_by_key.values())
    cleaned.sort(key=lambda it: _rank_key(it, is_directing=require_director))
    for item in cleaned:
        item.pop("_is_director", None)
    return cleaned


def build_person_filmography(
    raw: dict[str, Any],
    *,
    today_iso: str | None = None,
) -> dict[str, Any]:
    """Build ranked acting, directing, upcoming, and known_for filmography lists without dropping credits."""
    combined = raw.get("combined_credits") or {}
    cast_raw = combined.get("cast") or []
    crew_raw = combined.get("crew") or []

    acting_credits = _dedup_credits(cast_raw, require_director=False)
    directing_credits = _dedup_credits(crew_raw, require_director=True)

    resolved_today = today_iso or date.today().isoformat()
    prefer_directed = str(raw.get("known_for_department") or "").strip().lower() == "directing"

    all_unique: dict[tuple[str, int], dict[str, Any]] = {}
    director_keys = {
        ("tv" if c.get("media_type") == "tv" else "movie", int(c["id"]))
        for c in directing_credits
    }

    for credit in acting_credits:
        key = ("tv" if credit.get("media_type") == "tv" else "movie", int(credit["id"]))
        item = dict(credit)
        if key in director_keys:
            item["_is_director"] = True
        all_unique[key] = item

    for credit in directing_credits:
        key = ("tv" if credit.get("media_type") == "tv" else "movie", int(credit["id"]))
        if key not in all_unique:
            item = dict(credit)
            item["_is_director"] = True
            all_unique[key] = item

    upcoming_projects = [
        {k: v for k, v in c.items() if k != "_is_director"}
        for c in all_unique.values()
        if str(c.get("release_date") or c.get("first_air_date") or "").strip()[:10] > resolved_today
    ]
    upcoming_projects.sort(
        key=lambda it: str(it.get("release_date") or it.get("first_air_date") or "9999-12-31")
    )

    released_pool = [
        c
        for c in all_unique.values()
        if not (str(c.get("release_date") or c.get("first_air_date") or "").strip()[:10] > resolved_today)
    ]
    known_for_pool = released_pool if released_pool else list(all_unique.values())
    known_for_sorted = sorted(
        known_for_pool,
        key=lambda it: _rank_key(
            it,
            is_directing=bool(it.get("_is_director")),
            prefer_directed=prefer_directed,
        ),
    )
    known_for = [{k: v for k, v in item.items() if k != "_is_director"} for item in known_for_sorted[:12]]

    person_payload = {k: v for k, v in raw.items() if k != "combined_credits"}
    person_payload["acting_credits"] = acting_credits
    person_payload["directing_credits"] = directing_credits
    person_payload["upcoming_projects"] = upcoming_projects
    person_payload["known_for"] = known_for
    return person_payload
