"""Rebuilt CineMate Gist 6.0 orchestration service.

Replaces all legacy Gist 1.0–5.0 templates, fixed personality categories,
hardcoded roast formulas, and dual evaluator pipelines with a single clean
AI-driven pipeline grounded in the user's real CineMate dossier.
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from typing import Any, Callable

import requests
from flask import current_app, has_app_context
from pymongo.errors import PyMongoError

from app.models.follow_model import is_following_user
from app.models.gist_model import get_user_gist, upsert_user_gist
from app.models.review_model import list_reviews
from app.models.user_model import DEFAULT_PRIVACY_SETTINGS, USER_COLLECTION
from app.services import ai_provider_service
from app.services.gist_data_service import build_gist_dossier, compute_dossier_hash
from app.services.gist_prompt_service import (
    HUMOUR_LEVEL_LABELS,
    SPOILER_POLICY_VERSION,
    build_gist_system_prompt,
    build_gist_user_prompt,
    contains_prohibited_vocabulary,
    extract_spoiler_phrases,
    payload_contains_spoiler_leak,
    sanitize_prohibited_vocabulary,
)
from app.utils.errors import AuthorizationError, DatabaseConnectionError, NotFoundError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

GistProviderFn = Callable[[dict[str, Any], dict[str, Any] | None], dict[str, Any]]
GIST_GENERATION_VERSION = "6.0"

_DEFAULT_TIMEOUT_SECONDS = 25
_DEFAULT_MAX_RETRIES = 2
_DEFAULT_BACKOFF_SECONDS = 0.6
_DEFAULT_MAX_RETRY_WAIT_SECONDS = 5.0

_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT_EVENTS: dict[str, threading.Event] = {}
_INFLIGHT_RESULTS: dict[str, dict[str, Any]] = {}


def _normalize_humour_level(value: Any) -> int | None:
    """Normalize humour_level from integer or label (1-5) into an int, or None if invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = int(value)
        return num if 1 <= num <= 5 else None
    text = str(value).strip().lower()
    if text.isdigit():
        num = int(text)
        return num if 1 <= num <= 5 else None
    label_map = {label.lower(): lvl for lvl, label in HUMOUR_LEVEL_LABELS.items()}
    return label_map.get(text)


def _normalize_gist_language(value: Any) -> str:
    """Normalize language parameter to 'en', 'hi', or 'hinglish'."""
    raw = str(value or "en").strip().lower()
    if raw in {"hi", "hindi"}:
        return "hi"
    if raw in {"hinglish"}:
        return "hinglish"
    return "en"


def _resolve_timeout_and_retries() -> tuple[float, int]:
    timeout = _DEFAULT_TIMEOUT_SECONDS
    retries = _DEFAULT_MAX_RETRIES
    if has_app_context():
        try:
            timeout = max(5.0, float(current_app.config.get("GIST_PROVIDER_TIMEOUT_SECONDS", timeout)))
        except (TypeError, ValueError):
            timeout = _DEFAULT_TIMEOUT_SECONDS
        try:
            retries = max(0, min(3, int(current_app.config.get("GIST_MAX_RETRIES", retries))))
        except (TypeError, ValueError):
            retries = _DEFAULT_MAX_RETRIES
    return float(timeout), int(retries)


def _should_retry_exception(exc: Exception) -> bool:
    if isinstance(exc, requests.Timeout):
        return True
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return exc.response.status_code in {408, 429, 500, 502, 503, 504}
    if isinstance(exc, requests.RequestException):
        return True
    return False


def _retry_delay_seconds(attempt: int, exc: Exception) -> float:
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        raw_ra = exc.response.headers.get("Retry-After")
        if raw_ra:
            try:
                return min(_DEFAULT_MAX_RETRY_WAIT_SECONDS, max(0.1, float(raw_ra)))
            except ValueError:
                pass
    base = _DEFAULT_BACKOFF_SECONDS * (2**attempt)
    jitter = random.uniform(0.05, 0.35)
    return min(_DEFAULT_MAX_RETRY_WAIT_SECONDS, base + jitter)


def _strip_json_fences(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_json_gist(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw_text)
    if not cleaned:
        raise ValueError("Empty AI response text")
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("AI response did not contain a JSON object")
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("AI response JSON must be an object")
    return parsed


def _sanitize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    def _clean(val: Any) -> Any:
        if isinstance(val, str):
            return sanitize_prohibited_vocabulary(val).strip()
        if isinstance(val, list):
            return [_clean(item) for item in val if item is not None]
        if isinstance(val, dict):
            return {k: _clean(v) for k, v in val.items()}
        return val

    return _clean(payload)


def _normalize_ai_output(
    raw: dict[str, Any],
    *,
    humour_level: int,
    language: str,
    provider_used: str,
    provider_status: str,
) -> dict[str, Any]:
    """Normalize flexible AI JSON into the unified Gist 6.0 payload."""
    headline = str(raw.get("headline") or raw.get("title") or "").strip()
    vibe_summary = str(raw.get("vibe_summary") or raw.get("allegation") or "").strip()
    narrative = str(raw.get("narrative") or raw.get("roast") or "").strip()
    verdict_line = str(raw.get("verdict_line") or raw.get("punchline") or "").strip()

    raw_obs = raw.get("observations")
    if raw_obs is None:
        raw_obs = raw.get("allegations")
    observations = [
        str(item).strip()
        for item in (raw_obs if isinstance(raw_obs, list) else [])
        if str(item).strip()
    ][:6]

    raw_tags = raw.get("tags")
    if raw_tags is None:
        raw_tags = raw.get("obsessions")
    tags = [
        str(item).strip()
        for item in (raw_tags if isinstance(raw_tags, list) else [])
        if str(item).strip()
    ][:6]

    if not headline:
        raise ValueError("AI Gist output missing headline/title")
    if not (narrative or vibe_summary or observations):
        raise ValueError("AI Gist output missing narrative content")

    if not vibe_summary and observations:
        vibe_summary = observations[0]
    if not narrative:
        narrative = vibe_summary
    if not verdict_line:
        verdict_line = vibe_summary

    normalized = {
        "status": "ready",
        "generation_version": GIST_GENERATION_VERSION,
        "spoiler_policy_version": SPOILER_POLICY_VERSION,
        "provider_used": provider_used,
        "provider_status": provider_status,
        "language": language,
        "humour_intensity": {
            "level": humour_level,
            "label": HUMOUR_LEVEL_LABELS.get(humour_level, "Spicy"),
        },
        # Primary Gist 6.0 fields
        "headline": headline,
        "vibe_summary": vibe_summary,
        "narrative": narrative,
        "observations": observations,
        "tags": tags,
        "verdict_line": verdict_line,
        # Compatibility fields for Wrapped / ShareableGistCard / Profile
        "title": headline,
        "allegation": vibe_summary,
        "roast": narrative,
        "allegations": observations,
        "obsessions": tags,
        "punchline": verdict_line,
    }
    return _sanitize_payload(normalized)


def _call_gemini_gist(
    dossier: dict[str, Any],
    *,
    humour_level: int,
    language: str,
    api_key: str,
    model: str,
    timeout: float,
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    system_prompt = build_gist_system_prompt(humour_level=humour_level, language=language)
    user_prompt = build_gist_user_prompt(dossier)
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 1.05,
            "topP": 0.95,
            "maxOutputTokens": 1200,
            "responseMimeType": "application/json",
        },
    }
    resp = requests.post(
        url,
        params={"key": api_key},
        json=body,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json() or {}
    candidates = data.get("candidates") or []
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or [] if candidates else []
    text = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()
    return _parse_json_gist(text)


def _call_groq_gist(
    dossier: dict[str, Any],
    *,
    humour_level: int,
    language: str,
    api_key: str,
    model: str,
    timeout: float,
) -> dict[str, Any]:
    url = "https://api.groq.com/openai/v1/chat/completions"
    system_prompt = build_gist_system_prompt(humour_level=humour_level, language=language)
    user_prompt = build_gist_user_prompt(dossier)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 1.0,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json() or {}
    choices = data.get("choices") or []
    content = ((choices[0] or {}).get("message") or {}).get("content") or "" if choices else ""
    return _parse_json_gist(str(content))


def _invoke_provider_with_retry(
    provider_name: str,
    dossier: dict[str, Any],
    *,
    humour_level: int,
    language: str,
    api_key: str,
    model: str,
    timeout: float,
    max_retries: int,
) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        started = time.perf_counter()
        try:
            if provider_name == "gemini":
                parsed = _call_gemini_gist(
                    dossier,
                    humour_level=humour_level,
                    language=language,
                    api_key=api_key,
                    model=model,
                    timeout=timeout,
                )
            else:
                parsed = _call_groq_gist(
                    dossier,
                    humour_level=humour_level,
                    language=language,
                    api_key=api_key,
                    model=model,
                    timeout=timeout,
                )
            latency_ms = (time.perf_counter() - started) * 1000.0
            ai_provider_service.record_provider_success(provider_name, latency_ms=latency_ms, task_type="gist")
            return parsed
        except Exception as exc:
            last_exc = exc
            latency_ms = (time.perf_counter() - started) * 1000.0
            ai_provider_service.record_provider_failure(
                provider_name,
                exc,
                latency_ms=latency_ms,
                task_type="gist",
            )
            if attempt < max_retries and _should_retry_exception(exc):
                time.sleep(_retry_delay_seconds(attempt, exc))
                continue
            break
    assert last_exc is not None
    raise last_exc


def _build_minimal_evidence_fallback(
    dossier: dict[str, Any],
    *,
    humour_level: int,
    language: str,
) -> dict[str, Any]:
    """Minimal, honest fallback when all AI providers are temporarily unavailable.

    Contains no legacy personality categories or hardcoded archetype templates —
    only verified factual observations from the user's dossier.
    """
    watched = int(dossier.get("watched_count") or 0)
    rewatches = int(dossier.get("total_rewatches") or 0)
    top_genres = [g.get("name") for g in (dossier.get("top_genres") or []) if g.get("name")][:3]
    top_directors = [d.get("name") for d in (dossier.get("top_directors") or []) if d.get("name")][:2]
    avg_rating = (dossier.get("ratings_summary") or {}).get("average_rating") or dossier.get("average_rating")
    most_rewatched = (dossier.get("most_rewatched") or {}).get("title")

    facts: list[str] = []
    if watched:
        facts.append(f"Logged {watched} watched title{'s' if watched != 1 else ''} on RAID.")
    if rewatches and most_rewatched:
        facts.append(f"Rewatched '{most_rewatched}' ({rewatches} total rewatch{'es' if rewatches != 1 else ''}).")
    if top_genres:
        facts.append(f"Most-watched genres: {', '.join(top_genres)}.")
    if top_directors:
        facts.append(f"Recurring director{'s' if len(top_directors) > 1 else ''}: {', '.join(top_directors)}.")
    if isinstance(avg_rating, (int, float)):
        facts.append(f"Average rating across rated titles: {float(avg_rating):.1f}/10.")

    summary = (
        " ".join(facts[:2])
        if facts
        else "AI generation is temporarily unavailable; showing verified viewing facts."
    )
    headline = (
        f"{top_genres[0]} Regular"
        if top_genres
        else (f"{top_directors[0]} Follower" if top_directors else "RAID Watchlist Regular")
    )
    return _normalize_ai_output(
        {
            "headline": headline,
            "vibe_summary": summary,
            "narrative": summary,
            "observations": facts[:4],
            "tags": top_genres[:3] + top_directors[:2],
            "verdict_line": "Regenerate once the AI provider reconnects for the full creative roast.",
        },
        humour_level=humour_level,
        language=language,
        provider_used="evidence_fallback",
        provider_status="fallback",
    )


def _insufficient_activity_gist(
    *,
    humour_level: int,
    language: str,
    total_signals: int = 0,
    min_signals_required: int = 3,
) -> dict[str, Any]:
    return {
        "status": "insufficient_activity",
        "generation_version": GIST_GENERATION_VERSION,
        "spoiler_policy_version": SPOILER_POLICY_VERSION,
        "provider_used": "none",
        "provider_status": "insufficient_activity",
        "language": language,
        "humour_intensity": {
            "level": humour_level,
            "label": HUMOUR_LEVEL_LABELS.get(humour_level, "Spicy"),
        },
        "progress": {
            "current_signals": max(0, int(total_signals)),
            "required_signals": max(1, int(min_signals_required)),
        },
        "headline": "Still in the Opening Credits",
        "vibe_summary": f"Log at least {min_signals_required} cinematic signals (watches, ratings, rewatches, likes, or reviews) so RAID Gist has real receipts to work with.",
        "narrative": f"Not enough cinematic activity yet ({min(total_signals, min_signals_required)}/{min_signals_required} signals logged). Watch, rate, rewatch, like, or review titles and come back for the full Gist.",
        "observations": [],
        "tags": [],
        "verdict_line": f"Log at least {min_signals_required} cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist.",
        # Compatibility fields
        "title": "Still in the Opening Credits",
        "allegation": f"Log at least {min_signals_required} cinematic signals (watches, ratings, rewatches, likes, or reviews) so RAID Gist has real receipts to work with.",
        "roast": f"Not enough cinematic activity yet ({min(total_signals, min_signals_required)}/{min_signals_required} signals logged). Watch, rate, rewatch, like, or review titles and come back for the full Gist.",
        "allegations": [],
        "obsessions": [],
        "punchline": f"Log at least {min_signals_required} cinematic signals (watches, ratings, rewatches, likes, or reviews) to unlock your Cinematic Gist.",
    }


def _resolve_ai_credentials() -> dict[str, str]:
    from app.services.integration_config_service import get_active_credential

    gemini_key = str(get_active_credential("gemini") or "").strip()
    groq_key = str(get_active_credential("groq") or "").strip()
    gemini_model = ai_provider_service.DEFAULT_GEMINI_MODEL
    groq_model = ai_provider_service.DEFAULT_GROQ_MODEL
    if has_app_context():
        gemini_model = str(current_app.config.get("GEMINI_MODEL") or gemini_model).strip()
        groq_model = str(current_app.config.get("GROQ_MODEL") or groq_model).strip()
    return {
        "gemini_api_key": gemini_key,
        "groq_api_key": groq_key,
        "gemini_model": gemini_model,
        "groq_model": groq_model,
    }


def generate_gist_from_evidence(
    evidence: dict[str, Any],
    *,
    meme_context: dict[str, Any] | None = None,
    provider_fn: GistProviderFn | None = None,
    providers: dict[str, GistProviderFn] | list[tuple[str, GistProviderFn]] | None = None,
    blocked_spoiler_phrases: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a Gist 6.0 payload from the user's factual dossier."""
    ctx = meme_context if isinstance(meme_context, dict) else {}
    humour_level = _normalize_humour_level(ctx.get("humour_level")) or 3
    language = _normalize_gist_language(ctx.get("language"))

    if bool(evidence.get("insufficient_activity")) or int(evidence.get("watched_count") or 0) <= 0:
        return _insufficient_activity_gist(
            humour_level=humour_level,
            language=language,
            total_signals=int(evidence.get("total_signals") or 0),
            min_signals_required=int(evidence.get("min_signals_required") or 3),
        )

    if provider_fn is not None:
        raw = provider_fn(evidence, ctx)
        normalized = _normalize_ai_output(
            raw,
            humour_level=humour_level,
            language=language,
            provider_used=str(raw.get("provider_used") or "custom"),
            provider_status="success",
        )
        if not payload_contains_spoiler_leak(normalized, blocked_phrases=blocked_spoiler_phrases):
            return normalized
        logger.warning("Gist output rejected by spoiler validation; retrying provider_fn")
        retry_raw = provider_fn(evidence, ctx)
        retry_norm = _normalize_ai_output(
            retry_raw,
            humour_level=humour_level,
            language=language,
            provider_used=str(retry_raw.get("provider_used") or "custom"),
            provider_status="success",
        )
        if not payload_contains_spoiler_leak(retry_norm, blocked_phrases=blocked_spoiler_phrases):
            return retry_norm
        logger.warning("Retried Gist output failed spoiler validation; returning spoiler-safe fallback")
        return _build_minimal_evidence_fallback(evidence, humour_level=humour_level, language=language)

    if providers is not None:
        if isinstance(providers, dict):
            primary, fallback = ai_provider_service.get_provider_priority()
            ordered_names = [primary] + ([fallback] if fallback != primary else [])
            for k in providers:
                if k not in ordered_names:
                    ordered_names.append(k)
            provider_pairs = [(pname, providers[pname]) for pname in ordered_names if pname in providers]
        else:
            provider_pairs = list(providers)

        used_fallback = False
        for idx, (pname, fn) in enumerate(provider_pairs):
            if ai_provider_service.is_provider_in_cooldown(pname):
                used_fallback = True
                continue
            started = time.perf_counter()
            try:
                raw = fn(evidence, ctx)
                ai_provider_service.record_provider_success(
                    pname, latency_ms=(time.perf_counter() - started) * 1000.0, task_type="gist"
                )
                normalized = _normalize_ai_output(
                    raw,
                    humour_level=humour_level,
                    language=language,
                    provider_used=str(raw.get("provider_used") or pname),
                    provider_status="success",
                )
                if payload_contains_spoiler_leak(normalized, blocked_phrases=blocked_spoiler_phrases):
                    logger.warning("Gist provider output rejected by spoiler validation", extra={"provider": pname})
                    used_fallback = True
                    continue
                if idx > 0 or used_fallback:
                    ai_provider_service.record_fallback_used()
                return normalized
            except Exception as exc:
                ai_provider_service.record_provider_failure(
                    pname,
                    exc,
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                    task_type="gist",
                )
                used_fallback = True
                continue
        ai_provider_service.record_fallback_used()
        return _build_minimal_evidence_fallback(evidence, humour_level=humour_level, language=language)

    creds = _resolve_ai_credentials()
    primary, fallback = ai_provider_service.get_provider_priority()
    ordered_providers = [primary] + ([fallback] if fallback != primary else [])
    timeout, max_retries = _resolve_timeout_and_retries()

    used_fallback = False
    for idx, pname in enumerate(ordered_providers):
        api_key = creds["gemini_api_key"] if pname == "gemini" else creds["groq_api_key"]
        model = creds["gemini_model"] if pname == "gemini" else creds["groq_model"]
        if not api_key:
            continue
        if ai_provider_service.is_provider_in_cooldown(pname):
            logger.info("Skipping AI provider on cooldown for Gist", extra={"provider": pname})
            used_fallback = True
            continue
        try:
            parsed = _invoke_provider_with_retry(
                pname,
                evidence,
                humour_level=humour_level,
                language=language,
                api_key=api_key,
                model=model,
                timeout=timeout,
                max_retries=max_retries,
            )
            normalized = _normalize_ai_output(
                parsed,
                humour_level=humour_level,
                language=language,
                provider_used=pname,
                provider_status="success",
            )
            if payload_contains_spoiler_leak(normalized, blocked_phrases=blocked_spoiler_phrases):
                logger.warning("AI Gist output rejected by spoiler validation; trying next provider", extra={"provider": pname})
                used_fallback = True
                continue
            if idx > 0 or used_fallback:
                ai_provider_service.record_fallback_used()
            return normalized
        except Exception as exc:
            logger.warning(
                "AI Gist provider attempt failed",
                extra={"provider": pname, "error_type": type(exc).__name__},
            )
            used_fallback = True
            continue

    ai_provider_service.record_fallback_used()
    return _build_minimal_evidence_fallback(
        evidence,
        humour_level=humour_level,
        language=language,
    )


def _safe_get_user_gist(user_id: Any) -> dict[str, Any] | None:
    try:
        return get_user_gist(user_id)
    except DatabaseConnectionError as exc:
        logger.warning("Unable to read cached Gist from DB", extra={"error_type": type(exc).__name__})
        return None


def _safe_upsert_user_gist(
    user_id: Any,
    *,
    evidence_hash: str,
    evidence_snapshot: dict[str, Any],
    gist_payload: dict[str, Any],
    confidence: float,
    insufficient_activity: bool,
) -> dict[str, Any] | None:
    try:
        return upsert_user_gist(
            user_id,
            evidence_hash=evidence_hash,
            evidence_snapshot=evidence_snapshot,
            gist_payload=gist_payload,
            confidence=confidence,
            insufficient_activity=insufficient_activity,
        )
    except DatabaseConnectionError as exc:
        logger.warning("Unable to persist Gist to DB", extra={"error_type": type(exc).__name__})
        return None


def get_or_generate_gist(
    user_id: Any,
    *,
    force_regenerate: bool = False,
    meme_context: dict[str, Any] | None = None,
    provider_fn: GistProviderFn | None = None,
) -> dict[str, Any]:
    """Retrieve cached Gist 6.0 or generate a fresh one if activity/settings changed."""
    uid = validate_object_id(str(user_id) if not isinstance(user_id, str) else user_id, "user_id")
    ctx = meme_context if isinstance(meme_context, dict) else {}
    humour_level = _normalize_humour_level(ctx.get("humour_level")) or 3
    language = _normalize_gist_language(ctx.get("language"))

    dossier = build_gist_dossier(uid)
    dossier_hash = compute_dossier_hash(dossier)
    existing = _safe_get_user_gist(uid)

    existing_gist = (existing or {}).get("gist") or {}
    if (
        not force_regenerate
        and existing is not None
        and existing.get("evidence_hash") == dossier_hash
        and existing_gist.get("generation_version") == GIST_GENERATION_VERSION
        and existing_gist.get("spoiler_policy_version") == SPOILER_POLICY_VERSION
        and existing_gist.get("language") == language
        and (existing_gist.get("humour_intensity") or {}).get("level") == humour_level
        and not payload_contains_spoiler_leak(existing_gist)
    ):
        result = dict(existing)
        result["regenerated"] = False
        return result

    inflight_key = f"{uid}:{humour_level}:{language}"
    is_owner = False
    with _INFLIGHT_LOCK:
        event = _INFLIGHT_EVENTS.get(inflight_key)
        if event is None:
            event = threading.Event()
            _INFLIGHT_EVENTS[inflight_key] = event
            is_owner = True

    if not is_owner:
        event.wait(timeout=35.0)
        with _INFLIGHT_LOCK:
            shared = _INFLIGHT_RESULTS.get(inflight_key)
        if shared is not None:
            copy_res = dict(shared)
            copy_res["regenerated"] = False
            return copy_res
        latest = _safe_get_user_gist(uid)
        if latest is not None:
            latest_copy = dict(latest)
            latest_copy["regenerated"] = False
            return latest_copy

    try:
        try:
            user_reviews = list_reviews(user_id=uid, include_removed=False, limit=60)
        except Exception:
            user_reviews = []
        blocked_phrases = extract_spoiler_phrases(user_reviews)

        gist_payload = generate_gist_from_evidence(
            dossier,
            meme_context={"humour_level": humour_level, "language": language},
            provider_fn=provider_fn,
            blocked_spoiler_phrases=blocked_phrases,
        )
        saved = _safe_upsert_user_gist(
            uid,
            evidence_hash=dossier_hash,
            evidence_snapshot=dossier,
            gist_payload=gist_payload,
            confidence=float(dossier.get("confidence") or 0.0),
            insufficient_activity=bool(dossier.get("insufficient_activity", True)),
        )
        result = dict(saved) if saved else {
            "id": None,
            "user_id": str(uid),
            "version": int((existing or {}).get("version") or 1),
            "evidence_hash": dossier_hash,
            "evidence_snapshot": dossier,
            "gist": gist_payload,
            "confidence": float(dossier.get("confidence") or 0.0),
            "insufficient_activity": bool(dossier.get("insufficient_activity", True)),
        }
        result["regenerated"] = True
        with _INFLIGHT_LOCK:
            _INFLIGHT_RESULTS[inflight_key] = dict(result)
        return result
    finally:
        if is_owner:
            event.set()
            with _INFLIGHT_LOCK:
                _INFLIGHT_EVENTS.pop(inflight_key, None)
                _INFLIGHT_RESULTS.pop(inflight_key, None)


def get_profile_gist(target_user_id: Any, *, viewer_user_id: Any) -> dict[str, Any]:
    """Retrieve a user's stored Gist for profile viewing with strict privacy enforcement."""
    target_oid = validate_object_id(
        str(target_user_id) if not isinstance(target_user_id, str) else target_user_id,
        "user_id",
    )
    viewer_oid = validate_object_id(
        str(viewer_user_id) if not isinstance(viewer_user_id, str) else viewer_user_id,
        "viewer_user_id",
    )
    is_owner = str(target_oid) == str(viewer_oid)

    try:
        from app.extensions import mongo

        db = mongo.get_db()
        target_user = db[USER_COLLECTION].find_one({"_id": target_oid})
    except PyMongoError as exc:
        raise DatabaseConnectionError(
            message="Unable to verify user profile visibility.",
            details={"error_type": type(exc).__name__},
        ) from exc

    if not target_user:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    if not is_owner:
        from app.models.block_model import is_blocked_between

        if is_blocked_between(viewer_oid, target_oid):
            raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    privacy = {**DEFAULT_PRIVACY_SETTINGS, **(target_user.get("privacy_settings") or {})}
    visibility = str(privacy.get("profile_visibility") or target_user.get("profile_visibility") or "public").lower()

    if not is_owner:
        if visibility == "private":
            raise AuthorizationError(message="This profile is private.", code="PROFILE_PRIVATE")
        if visibility == "followers" and not is_following_user(viewer_oid, target_oid):
            raise AuthorizationError(
                message="Only approved followers can view this profile.",
                code="PROFILE_FOLLOWERS_ONLY",
            )
        if not bool(privacy.get("show_gist", True)):
            raise AuthorizationError(
                message="This user's Cinematic Gist is private.",
                code="GIST_PRIVATE",
            )

    stored = get_user_gist(target_oid)
    if not stored:
        return {"status": "not_generated", "gist": None}

    stored_gist = stored.get("gist") or {}
    if (
        stored_gist.get("spoiler_policy_version") != SPOILER_POLICY_VERSION
        or payload_contains_spoiler_leak(stored_gist)
    ):
        stored = get_or_generate_gist(
            target_oid,
            force_regenerate=True,
            meme_context={
                "language": stored_gist.get("language") or "en",
                "humour_level": (stored_gist.get("humour_intensity") or {}).get("level") or 3,
            },
        )

    public_gist = {
        "id": stored.get("id"),
        "user_id": stored.get("user_id"),
        "version": stored.get("version"),
        "gist": stored.get("gist"),
        "confidence": stored.get("confidence"),
        "insufficient_activity": stored.get("insufficient_activity"),
        "generated_at": stored.get("generated_at"),
        "updated_at": stored.get("updated_at"),
    }
    return {"status": "ready", "gist": public_gist}
