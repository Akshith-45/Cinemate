"""Conversational CineMate AI movie discovery assistant service."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

import requests
from flask import current_app, has_app_context

from app.services import ai_provider_service, tmdb_service
from app.services.personality_service import build_personality_evidence
from app.utils.errors import AppError, ValidationError
from app.utils.validators import sanitize_plain_text

logger = logging.getLogger(__name__)

AssistantProviderFn = Callable[[str], dict[str, Any]]
MAX_HISTORY_TURNS = 8
MAX_MESSAGE_LENGTH = 800


def _build_user_taste_context(user_id: str | None) -> dict[str, Any]:
    if not user_id:
        return {"authenticated": False}
    try:
        ev = build_personality_evidence(user_id)
        return {
            "authenticated": True,
            "watched_count": int(ev.get("watched_count", 0) or 0),
            "top_genres": [g.get("name") for g in (ev.get("top_genres") or [])[:5] if g.get("name")],
            "top_directors": [d.get("name") for d in (ev.get("top_directors") or [])[:4] if d.get("name")],
            "top_actors": [a.get("name") for a in (ev.get("top_actors") or [])[:4] if a.get("name")],
            "recent_watched": list(ev.get("sample_watched_titles") or [])[:6],
            "watchlist_titles": list(ev.get("watchlist_titles") or [])[:5],
        }
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning(
            "Unable to load user taste context for assistant",
            extra={"error_type": type(exc).__name__},
        )
        return {"authenticated": True}


def _sanitize_history(history: Any) -> list[dict[str, str]]:
    if not isinstance(history, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in history[-MAX_HISTORY_TURNS:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        content = sanitize_plain_text(
            str(item.get("content") or ""),
            collapse_whitespace=True,
            allow_newlines=True,
        )[:800]
        if content:
            cleaned.append({"role": role, "content": content})
    return cleaned


def _build_assistant_prompt(
    message: str,
    *,
    taste_context: dict[str, Any],
    history: list[dict[str, str]],
) -> str:
    return (
        "You are CineMate AI, a knowledgeable, friendly, and honest movie & TV discovery assistant.\n"
        "RULES:\n"
        "- Understand the user's natural-language request (mood, genre, similar films, directors, actors, pacing, language).\n"
        "- Use the user's CineMate Taste Context when relevant, but never invent watch history they do not have.\n"
        "- Do not fabricate obscure box-office numbers, release dates, or facts you are unsure about; if uncertain, say so honestly.\n"
        "- Suggest 3 to 5 real, specific movies or TV shows in 'suggested_titles' so the backend can match them to live TMDB records.\n"
        "- Keep 'reply' concise, helpful, and conversational (2-4 sentences plus brief context).\n\n"
        f"User Taste Context: {json.dumps(taste_context, default=str)}\n"
        f"Recent Conversation: {json.dumps(history, default=str)}\n"
        f"Current User Message: {json.dumps(message)}\n\n"
        "RETURN STRICT JSON:\n"
        "{\n"
        '  "reply": "Helpful conversational response",\n'
        '  "suggested_titles": [\n'
        '    {"title": "Exact Movie or Show Title", "media_type": "movie", "year": 2014, "reason": "1-sentence why it fits"}\n'
        "  ],\n"
        '  "search_queries": ["1-2 fallback TMDB search keywords"]\n'
        "}"
    )


def _parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Assistant response must be a JSON object.")
    return parsed


def _call_gemini_assistant(prompt: str) -> dict[str, Any]:
    from app.services.integration_config_service import get_active_credential

    api_key = get_active_credential("gemini")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    timeout = min(int(current_app.config.get("GIST_PROVIDER_TIMEOUT_SECONDS", 20)), 12)
    model = ai_provider_service.DEFAULT_GEMINI_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    res = requests.post(
        url,
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.65,
                "responseMimeType": "application/json",
            },
        },
        timeout=timeout,
    )
    res.raise_for_status()
    payload = res.json()
    text = (
        payload.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    return _parse_json_response(text)


def _call_groq_assistant(prompt: str) -> dict[str, Any]:
    from app.services.integration_config_service import get_active_credential

    api_key = get_active_credential("groq")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")
    timeout = min(int(current_app.config.get("GIST_PROVIDER_TIMEOUT_SECONDS", 20)), 12)
    model = ai_provider_service.DEFAULT_GROQ_MODEL
    res = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0.65,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Return strict JSON only."},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=timeout,
    )
    res.raise_for_status()
    payload = res.json()
    text = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
    return _parse_json_response(text)


_NL_GENRE_MAP: dict[str, int] = {
    "action": 28,
    "adventure": 12,
    "animation": 16,
    "anime": 16,
    "comedy": 35,
    "funny": 35,
    "feel-good": 35,
    "feel good": 35,
    "crime": 80,
    "documentary": 99,
    "drama": 18,
    "family": 10751,
    "fantasy": 14,
    "history": 36,
    "horror": 27,
    "scary": 27,
    "music": 10402,
    "mystery": 9648,
    "romance": 10749,
    "romantic": 10749,
    "sci-fi": 878,
    "scifi": 878,
    "science fiction": 878,
    "space": 878,
    "thriller": 53,
    "mind-bending": 53,
    "suspense": 53,
    "war": 10752,
    "western": 37,
}


def _discover_fallback_titles(query_text: str, seen_keys: set[tuple[str, int]]) -> list[dict[str, Any]]:
    """Fallback to TMDB discover/trending when a natural-language sentence has no literal title match."""
    lower = query_text.lower()
    matched_genre_ids = [
        gid for kw, gid in _NL_GENRE_MAP.items() if kw in lower
    ]
    unique_genres = list(dict.fromkeys(matched_genre_ids))[:3]
    rows: list[dict[str, Any]] = []
    try:
        if unique_genres:
            res = tmdb_service.discover_movies(
                genre_ids=unique_genres,
                sort_by="vote_average.desc",
                vote_average_gte=7.0,
                page=1,
            )
            rows = (res or {}).get("results") or []
        if not rows:
            res = tmdb_service.get_trending(media_type="movie", time_window="week", page=1)
            rows = (res or {}).get("results") or []
    except AppError:
        return []

    out: list[dict[str, Any]] = []
    for row in rows:
        tid = row.get("id")
        if not isinstance(tid, int) or ("movie", tid) in seen_keys:
            continue
        seen_keys.add(("movie", tid))
        out.append(
            {
                "tmdb_id": tid,
                "media_type": "movie",
                "title": row.get("title") or row.get("name") or "Untitled",
                "poster_path": row.get("poster_path"),
                "release_date": row.get("release_date") or "",
                "vote_average": row.get("vote_average"),
                "overview": str(row.get("overview") or "")[:240],
                "reason": "Matched from CineMate TMDB genre & discovery catalog.",
            }
        )
        if len(out) >= 5:
            break
    return out


def _resolve_tmdb_records(
    suggested_titles: list[dict[str, Any]],
    *,
    fallback_query: str = "",
) -> list[dict[str, Any]]:
    """Ground AI-suggested titles in real TMDB movie/TV records."""
    if not has_app_context() or not str(current_app.config.get("TMDB_ACCESS_TOKEN", "")).strip():
        return []

    resolved: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int]] = set()

    for item in suggested_titles[:6]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        mtype = "tv" if str(item.get("media_type") or "").strip().lower() == "tv" else "movie"
        year = item.get("year")
        year_int = int(year) if isinstance(year, int) and 1888 <= year <= 2100 else None
        reason = str(item.get("reason") or "").strip()[:240]

        try:
            res = (
                tmdb_service.search_tv(query=title, page=1, first_air_date_year=year_int)
                if mtype == "tv"
                else tmdb_service.search_movies(query=title, page=1, year=year_int)
            )
            results = (res or {}).get("results") or []
            if not results and year_int is not None:
                res = (
                    tmdb_service.search_tv(query=title, page=1)
                    if mtype == "tv"
                    else tmdb_service.search_movies(query=title, page=1)
                )
                results = (res or {}).get("results") or []
            if not results:
                continue
            top = results[0]
            tid = top.get("id")
            if not isinstance(tid, int):
                continue
            key = (mtype, tid)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            resolved.append(
                {
                    "tmdb_id": tid,
                    "media_type": mtype,
                    "title": top.get("title") or top.get("name") or title,
                    "poster_path": top.get("poster_path"),
                    "release_date": top.get("release_date") or top.get("first_air_date") or "",
                    "vote_average": top.get("vote_average"),
                    "overview": str(top.get("overview") or "")[:240],
                    "reason": reason,
                }
            )
        except AppError:
            continue

    if not resolved and fallback_query:
        try:
            multi = tmdb_service.search_multi(query=fallback_query[:80], page=1)
            for row in (multi or {}).get("results") or []:
                mtype = row.get("media_type")
                if mtype not in {"movie", "tv"}:
                    continue
                tid = row.get("id")
                if not isinstance(tid, int) or (mtype, tid) in seen_keys:
                    continue
                seen_keys.add((mtype, tid))
                resolved.append(
                    {
                        "tmdb_id": tid,
                        "media_type": mtype,
                        "title": row.get("title") or row.get("name") or "Untitled",
                        "poster_path": row.get("poster_path"),
                        "release_date": row.get("release_date") or row.get("first_air_date") or "",
                        "vote_average": row.get("vote_average"),
                        "overview": str(row.get("overview") or "")[:240],
                        "reason": "Matched from CineMate TMDB catalog.",
                    }
                )
                if len(resolved) >= 5:
                    break
        except AppError:
            pass

    if not resolved and fallback_query:
        resolved.extend(_discover_fallback_titles(fallback_query, seen_keys))

    return resolved[:5]


def chat_with_assistant(
    message: Any,
    *,
    user_id: str | None = None,
    history: Any = None,
    providers: dict[str, AssistantProviderFn] | None = None,
) -> dict[str, Any]:
    """Process a conversational movie discovery request using AI + TMDB grounding."""
    if not isinstance(message, str) or not message.strip():
        raise ValidationError(
            message="Validation failed",
            errors={"message": "Please enter a question or movie request."},
        )
    cleaned_message = sanitize_plain_text(
        message, collapse_whitespace=True, allow_newlines=True
    )[:MAX_MESSAGE_LENGTH]
    if not cleaned_message:
        raise ValidationError(
            message="Validation failed",
            errors={"message": "Please enter a valid message."},
        )

    cleaned_history = _sanitize_history(history)
    taste_context = _build_user_taste_context(user_id)
    prompt = _build_assistant_prompt(
        cleaned_message,
        taste_context=taste_context,
        history=cleaned_history,
    )

    primary, fallback = ai_provider_service.get_provider_priority()
    chain = [primary]
    if fallback and fallback != "none" and fallback not in chain:
        chain.append(fallback)

    using_custom = providers is not None
    active_providers = providers if providers is not None else {
        "gemini": _call_gemini_assistant,
        "groq": _call_groq_assistant,
    }

    ai_payload: dict[str, Any] | None = None
    provider_used = "catalog_fallback"
    provider_status = "fallback"
    fallback_used = False

    for idx, pname in enumerate(chain):
        fn = active_providers.get(pname)
        if fn is None:
            continue
        if not using_custom and ai_provider_service.is_provider_in_cooldown(pname):
            ai_provider_service.record_fallback_used()
            fallback_used = True
            continue
        t0 = time.perf_counter()
        try:
            raw = fn(prompt)
            if not isinstance(raw, dict) or not str(raw.get("reply") or "").strip():
                raise ValueError("Assistant returned an empty reply.")
            ai_payload = raw
            provider_used = pname
            provider_status = "success"
            ai_provider_service.record_provider_success(
                pname, latency_ms=(time.perf_counter() - t0) * 1000
            )
            break
        except Exception as exc:
            ai_provider_service.record_provider_failure(
                pname, exc, latency_ms=(time.perf_counter() - t0) * 1000
            )
            if idx + 1 < len(chain):
                ai_provider_service.record_fallback_used()
                fallback_used = True
            logger.warning(
                "CineMate AI Assistant provider failed",
                extra={"provider": pname, "error_type": type(exc).__name__},
            )

    if ai_payload is not None:
        reply = str(ai_payload.get("reply") or "").strip()
        suggested = ai_payload.get("suggested_titles") or []
        queries = ai_payload.get("search_queries") or []
        fb_query = str(queries[0]) if isinstance(queries, list) and queries else ""
        recommendations = _resolve_tmdb_records(
            suggested if isinstance(suggested, list) else [],
            fallback_query=fb_query,
        )
        return {
            "reply": reply,
            "recommendations": recommendations,
            "provider_used": provider_used,
            "provider_status": provider_status,
            "fallback_used": fallback_used,
            "personalized": bool(taste_context.get("watched_count", 0) > 0),
        }

    # Honest fallback when AI providers are unavailable
    recommendations = _resolve_tmdb_records([], fallback_query=cleaned_message)
    if recommendations:
        reply = (
            "Our AI assistant providers are temporarily unavailable, so I searched the live "
            "CineMate catalog directly for matching titles."
        )
    else:
        reply = (
            "Our AI assistant providers are temporarily unavailable and no direct catalog match "
            "was found for that phrasing. Try naming a title, actor, director, or genre."
        )
    return {
        "reply": reply,
        "recommendations": recommendations,
        "provider_used": "catalog_fallback",
        "provider_status": "fallback",
        "fallback_used": True,
        "personalized": False,
    }
