"""General-purpose, metadata-driven TV recommendation eligibility and ranking engine."""

from __future__ import annotations

import math
import re
from typing import Any

from app.services.person_filmography_service import (
    _AWARD_OR_MISC_RE,
    _DOCUMENTARY_TITLE_RE,
    _SELF_OR_GUEST_CHAR_RE,
    _TALK_OR_INTERVIEW_RE,
)

# TMDB TV genre IDs
TV_GENRE_ACTION_ADVENTURE = 10759
TV_GENRE_ANIMATION = 16
TV_GENRE_COMEDY = 35
TV_GENRE_CRIME = 80
TV_GENRE_DOCUMENTARY = 99
TV_GENRE_DRAMA = 18
TV_GENRE_FAMILY = 10751
TV_GENRE_KIDS = 10762
TV_GENRE_MYSTERY = 9648
TV_GENRE_NEWS = 10763
TV_GENRE_REALITY = 10764
TV_GENRE_SCIFI_FANTASY = 10765
TV_GENRE_SOAP = 10766
TV_GENRE_TALK = 10767
TV_GENRE_WAR_POLITICS = 10768
TV_GENRE_WESTERN = 37

_NON_COMPARABLE_TV_GENRES: frozenset[int] = frozenset({TV_GENRE_TALK, TV_GENRE_NEWS})

_TV_GENRE_LABELS: dict[int, str] = {
    TV_GENRE_ACTION_ADVENTURE: "Action & Adventure",
    TV_GENRE_ANIMATION: "Animation",
    TV_GENRE_COMEDY: "Comedy",
    TV_GENRE_CRIME: "Crime",
    TV_GENRE_DOCUMENTARY: "Documentary",
    TV_GENRE_DRAMA: "Drama",
    TV_GENRE_FAMILY: "Family",
    TV_GENRE_KIDS: "Kids",
    TV_GENRE_MYSTERY: "Mystery",
    TV_GENRE_NEWS: "News",
    TV_GENRE_REALITY: "Reality",
    TV_GENRE_SCIFI_FANTASY: "Sci-Fi & Fantasy",
    TV_GENRE_SOAP: "Soap",
    TV_GENRE_TALK: "Talk",
    TV_GENRE_WAR_POLITICS: "War & Politics",
    TV_GENRE_WESTERN: "Western",
}

_STOPWORDS: frozenset[str] = frozenset(
    {
        "about", "after", "against", "alone", "along", "also", "among", "another",
        "around", "because", "before", "behind", "being", "between", "both", "could",
        "during", "each", "either", "every", "first", "following", "found", "from",
        "have", "having", "into", "just", "life", "lives", "make", "makes", "more",
        "most", "much", "must", "never", "only", "other", "over", "same", "series",
        "several", "should", "show", "since", "some", "soon", "still", "story",
        "such", "take", "takes", "that", "their", "them", "then", "there", "these",
        "they", "this", "those", "three", "through", "time", "together", "under",
        "until", "very", "what", "when", "where", "which", "while", "with", "within",
        "without", "world", "years", "young",
    }
)

_TOKEN_RE = re.compile(r"[a-z][a-z0-9'-]{3,}")


def _extract_genre_ids(payload: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for g in payload.get("genres") or []:
        if isinstance(g, dict) and isinstance(g.get("id"), int) and not isinstance(g.get("id"), bool):
            ids.add(g["id"])
    for gid in payload.get("genre_ids") or []:
        if isinstance(gid, int) and not isinstance(gid, bool):
            ids.add(gid)
    return ids


def _extract_keywords(payload: dict[str, Any]) -> set[str]:
    kw_set: set[str] = set()
    raw_kw = payload.get("keywords")
    items = []
    if isinstance(raw_kw, dict):
        items = raw_kw.get("results") or raw_kw.get("keywords") or []
    elif isinstance(raw_kw, list):
        items = raw_kw
    for item in items:
        if isinstance(item, dict) and item.get("name"):
            kw_set.add(str(item["name"]).strip().lower())
        elif isinstance(item, str) and item.strip():
            kw_set.add(item.strip().lower())
    return kw_set


def _extract_narrative_tokens(text: Any) -> set[str]:
    if not isinstance(text, str) or not text.strip():
        return set()
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if tok not in _STOPWORDS
    }


def classify_tv_format(payload: dict[str, Any]) -> str:
    """Classify a TV item into a general format bucket based on TMDB metadata."""
    title = str(
        payload.get("name")
        or payload.get("title")
        or payload.get("original_name")
        or payload.get("original_title")
        or ""
    ).strip()
    character = str(payload.get("character") or "").strip()
    genres = _extract_genre_ids(payload)

    if _AWARD_OR_MISC_RE.search(title):
        return "award_misc"
    if character and "archive footage" in character.lower():
        return "award_misc"

    if genres & _NON_COMPARABLE_TV_GENRES or _TALK_OR_INTERVIEW_RE.search(title):
        return "talk_news"

    if TV_GENRE_DOCUMENTARY in genres or _DOCUMENTARY_TITLE_RE.search(title):
        return "documentary"

    if TV_GENRE_REALITY in genres:
        return "reality"

    if character and _SELF_OR_GUEST_CHAR_RE.match(character):
        # Unscripted self/guest appearance without scripted genres
        scripted_core = {
            TV_GENRE_DRAMA,
            TV_GENRE_COMEDY,
            TV_GENRE_CRIME,
            TV_GENRE_MYSTERY,
            TV_GENRE_SCIFI_FANTASY,
            TV_GENRE_ACTION_ADVENTURE,
            TV_GENRE_ANIMATION,
        }
        if not (genres & scripted_core):
            return "talk_news"

    if TV_GENRE_ANIMATION in genres:
        return "animation"

    return "scripted"


def analyze_tv_source_identity(
    target_feature: dict[str, Any],
    details: dict[str, Any],
) -> dict[str, Any]:
    """Build a dynamic metadata profile of the source TV show."""
    genres = _extract_genre_ids(details) | _extract_genre_ids(target_feature)
    keywords = _extract_keywords(details) | _extract_keywords(target_feature)
    themes = set(target_feature.get("themes") or [])
    patterns = set(target_feature.get("storytelling_patterns") or [])
    overview = str(details.get("overview") or target_feature.get("overview") or "")
    tagline = str(details.get("tagline") or "")
    narrative_tokens = _extract_narrative_tokens(f"{overview} {tagline}")

    creator_ids: set[int] = set()
    creator_names: dict[int, str] = {}
    for c in details.get("created_by") or []:
        if isinstance(c, dict) and c.get("id"):
            cid = int(c["id"])
            creator_ids.add(cid)
            creator_names[cid] = str(c.get("name") or "").strip()
    for d in target_feature.get("directors") or []:
        if isinstance(d, dict) and d.get("id"):
            did = int(d["id"])
            creator_ids.add(did)
            creator_names[did] = str(d.get("name") or "").strip()

    company_ids: set[int] = {
        int(pc["id"])
        for pc in (details.get("production_companies") or [])
        if isinstance(pc, dict) and pc.get("id")
    }

    source_format = classify_tv_format(
        {
            "name": details.get("name") or target_feature.get("title") or "",
            "genres": [{"id": g} for g in genres],
        }
    )

    return {
        "tmdb_id": int(details.get("id") or target_feature.get("tmdb_id") or 0),
        "title": str(details.get("name") or target_feature.get("title") or ""),
        "genres": genres,
        "keywords": keywords,
        "themes": themes,
        "patterns": patterns,
        "narrative_tokens": narrative_tokens,
        "creator_ids": creator_ids,
        "creator_names": creator_names,
        "company_ids": company_ids,
        "language": str(
            details.get("original_language") or target_feature.get("original_language") or ""
        ).strip().lower(),
        "format": source_format,
    }


def evaluate_and_score_tv_candidate(
    source: dict[str, Any],
    candidate: dict[str, Any],
    *,
    relationship_hint: str = "similar",
    shared_cast_count: int = 0,
    shared_creator_names: list[str] | None = None,
    has_character_match: bool = False,
) -> tuple[bool, float, str, str]:
    """Determine if a TV candidate is genuinely comparable and compute a balanced relevance score.

    Returns (eligible, score, relationship_label, explanation).
    """
    if not isinstance(candidate, dict):
        return False, 0.0, "", ""

    cand_format = classify_tv_format(candidate)
    src_format = source["format"]

    # Always exclude award ceremonies & miscellaneous specials
    if cand_format == "award_misc":
        return False, 0.0, "", ""

    # Exclude talk shows, interviews, news, and late-night programmes unless source itself is talk/news
    if cand_format == "talk_news" and src_format != "talk_news":
        return False, 0.0, "", ""

    # Format compatibility checks for specialized formats
    if src_format == "documentary" and cand_format not in {"documentary", "scripted"}:
        return False, 0.0, "", ""
    if src_format == "reality" and cand_format not in {"reality"}:
        return False, 0.0, "", ""
    if src_format in {"scripted", "animation"} and cand_format in {"reality", "talk_news", "award_misc"}:
        return False, 0.0, "", ""

    cand_genres = _extract_genre_ids(candidate)
    cand_keywords = _extract_keywords(candidate)
    cand_themes = set(candidate.get("themes") or [])
    cand_patterns = set(candidate.get("storytelling_patterns") or [])
    cand_tokens = _extract_narrative_tokens(candidate.get("overview") or "")
    cand_creators = {
        int(c["id"])
        for c in (candidate.get("created_by") or [])
        if isinstance(c, dict) and c.get("id")
    } | {
        int(d["id"])
        for d in (candidate.get("directors") or [])
        if isinstance(d, dict) and d.get("id")
    }
    cand_companies = {
        int(pc["id"])
        for pc in (candidate.get("production_companies") or [])
        if isinstance(pc, dict) and pc.get("id")
    }

    shared_genres = source["genres"] & cand_genres
    shared_keywords = source["keywords"] & cand_keywords
    shared_themes = (source["themes"] & cand_themes) | (source["patterns"] & cand_patterns)
    shared_tokens = source["narrative_tokens"] & cand_tokens
    shared_creators = source["creator_ids"] & cand_creators
    shared_companies = source["company_ids"] & cand_companies

    has_creator_overlap = bool(shared_creators or shared_creator_names)
    has_strong_signal = (
        has_character_match
        or has_creator_overlap
        or bool(shared_companies)
        or len(shared_genres) >= 1
        or len(shared_keywords) >= 1
        or len(shared_themes) >= 1
        or len(shared_tokens) >= 3
    )

    # Require genuine relevance; never pad with unrelated shows
    if not has_strong_signal:
        return False, 0.0, "", ""

    # If candidate only matched via cast (e.g. shared actor across unrelated genres) and has zero genre/theme/keyword/token overlap, reject weak cast-only matches
    if (
        relationship_hint == "combined_cast"
        and not shared_genres
        and not shared_keywords
        and not shared_themes
        and len(shared_tokens) < 2
        and not has_character_match
        and not has_creator_overlap
    ):
        return False, 0.0, "", ""

    # Low-signal noise filter (unless creator/character match)
    vote_count = candidate.get("vote_count")
    popularity = float(candidate.get("popularity") or 0.0)
    if (
        isinstance(vote_count, int)
        and vote_count < 8
        and popularity < 3.0
        and not has_creator_overlap
        and not has_character_match
    ):
        return False, 0.0, "", ""

    # Compute adaptive multi-signal score
    score = 0.0

    # 1. Genre & theme similarity (0..34)
    if source["genres"] and cand_genres:
        genre_union = len(source["genres"] | cand_genres)
        genre_jaccard = len(shared_genres) / max(1, genre_union)
        score += min(24.0, len(shared_genres) * 7.5 + genre_jaccard * 10.0)
    score += min(10.0, len(shared_themes) * 4.5)

    # 2. Narrative & keyword similarity (0..22)
    score += min(14.0, len(shared_keywords) * 5.0)
    score += min(8.0, len(shared_tokens) * 1.8)

    # 3. Format & content-type compatibility (0..12)
    if cand_format == src_format:
        score += 12.0
    elif src_format == "animation" and cand_format == "scripted" and shared_genres:
        score += 4.0
    elif src_format == "documentary" and cand_format == "scripted":
        score -= 4.0

    # 4. Creator / production / franchise relationships (0..16)
    if has_character_match:
        score += 16.0
    if has_creator_overlap:
        score += 12.0
    if shared_companies:
        score += 6.0

    # 5. Cast similarity (supporting signal, 0..10)
    if shared_cast_count >= 2:
        score += min(10.0, 4.0 + shared_cast_count * 2.0)
    elif shared_cast_count == 1:
        score += 3.0

    # 6. Quality & popularity supporting signal (0..10)
    vote_avg = float(candidate.get("vote_average") or 0.0)
    vc = max(0, int(vote_count or 0))
    score += min(5.0, vote_avg * 0.5)
    score += min(5.0, math.log1p(vc) * 0.55 + math.log1p(max(0.0, popularity)) * 0.25)

    # Language continuity mild bonus
    cand_lang = str(candidate.get("original_language") or "").strip().lower()
    if source["language"] and cand_lang == source["language"]:
        score += 3.0

    # Require minimum relevance threshold so weak coincidental matches are never shown
    if score < 24.0:
        return False, 0.0, "", ""

    # Build accurate label & explanation
    shared_genre_names = [
        _TV_GENRE_LABELS[gid]
        for gid in sorted(shared_genres)
        if gid in _TV_GENRE_LABELS
    ]
    if shared_creator_names:
        label = "Same Creator"
        expl = f"From {', '.join(shared_creator_names[:2])} with compatible {', '.join(shared_genre_names[:2]).lower() or 'series'} tone."
    elif shared_genre_names:
        label = " · ".join(shared_genre_names[:2])
        if shared_keywords:
            kw_preview = ", ".join(sorted(shared_keywords)[:2])
            expl = f"Shares {' & '.join(g.lower() for g in shared_genre_names[:2])} elements and {kw_preview} themes."
        else:
            expl = f"Shares {' & '.join(g.lower() for g in shared_genre_names[:2])} storytelling with {source['title']}."
    elif shared_themes:
        theme_preview = next(iter(sorted(shared_themes))).replace("_", " ")
        label = "Similar Themes"
        expl = f"Explores similar {theme_preview} themes to {source['title']}."
    else:
        label = "Similar Series"
        expl = f"Compatible format and narrative premise with {source['title']}."

    return True, score, label, expl
