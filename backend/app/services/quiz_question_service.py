"""Movie-specific quiz question generation (Gemini primary, Groq fallback, grounded TMDB fallback)."""

from __future__ import annotations

import json
import logging
import random
import re
import time
from typing import Any

import requests
from flask import current_app, has_app_context

from app.models import (
    find_approved_questions_for_movies,
    get_movie_feature,
    save_questions,
)
from app.models.quiz_question_model import VALID_QUIZ_DIFFICULTIES, validate_question_payload
from app.services import ai_provider_service, tmdb_service

logger = logging.getLogger(__name__)

_CONTEXT_STOPWORDS: frozenset[str] = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "into", "about", "movie", "film", "story"}
)


def _build_question_prompt(
    movie_title: str,
    context: dict[str, Any],
    *,
    count: int,
    difficulty: str,
) -> str:
    diff_label = "medium, hard, and expert" if difficulty == "mixed" else difficulty
    return (
        f"You are creating competitive movie battle questions for CineMate about '{movie_title}'.\n"
        f"Generate {count} non-trivial {diff_label} multiple-choice questions strictly grounded in the source context.\n"
        "Do NOT invent plot events, dialogue, or character motivations not supported by the source context.\n"
        "Every question MUST have 4 distinct options, 1 unambiguous correct_index (0-3), a concise explanation, "
        "and an 'evidence' string quoting or citing the exact supporting fact from the source context.\n"
        f"Source context: {json.dumps(context, default=str)[:2200]}\n"
        "Return strict JSON: {\"questions\": [{\"question_text\": str, \"options\": [str, str, str, str], "
        "\"correct_index\": int, \"explanation\": str, \"evidence\": str, "
        "\"difficulty\": \"medium\"|\"hard\"|\"expert\", "
        "\"category\": \"plot_details\"|\"character_motivations\"|\"story_consequences\"|\"narrative_structure\"|\"filmmaking_decisions\"}]}"
    )


def _extract_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()
        if len(tok) >= 3 and tok not in _CONTEXT_STOPWORDS
    }


def _verify_ai_question_evidence(question: dict[str, Any], context: dict[str, Any]) -> bool:
    """Verify AI question cites concrete evidence grounded in the movie's verified context."""
    evidence = str(question.get("evidence") or "").strip()
    if len(evidence) < 12:
        return False

    context_blob = " ".join(
        [
            str(context.get("title") or ""),
            str(context.get("overview") or ""),
            str(context.get("release_year") or ""),
            " ".join(str(g) for g in (context.get("genres") or [])),
            " ".join(str(t) for t in (context.get("themes") or [])),
            " ".join(str(c) for c in (context.get("characters") or [])),
            " ".join(str(d) for d in (context.get("directors") or [])),
        ]
    )
    context_tokens = _extract_tokens(context_blob)
    evidence_tokens = _extract_tokens(evidence)
    if not context_tokens or not evidence_tokens:
        return False

    overlap = context_tokens & evidence_tokens
    return len(overlap) >= 2


def _parse_ai_questions(raw_text: str) -> list[dict[str, Any]]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
        return parsed["questions"]
    if isinstance(parsed, list):
        return parsed
    raise ValueError("AI response did not contain a questions list.")


def _call_gemini_questions(prompt: str) -> list[dict[str, Any]]:
    if not has_app_context():
        raise RuntimeError("No app context")
    from app.services.integration_config_service import get_active_credential

    api_key = get_active_credential("gemini")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    res = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{ai_provider_service.DEFAULT_GEMINI_MODEL}:generateContent",
        headers={"x-goog-api-key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6},
        },
        timeout=12,
    )
    res.raise_for_status()
    text = (
        res.json()
        .get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    return _parse_ai_questions(text)


def _call_groq_questions(prompt: str) -> list[dict[str, Any]]:
    if not has_app_context():
        raise RuntimeError("No app context")
    from app.services.integration_config_service import get_active_credential

    api_key = get_active_credential("groq")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not configured")
    res = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": ai_provider_service.DEFAULT_GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.6,
        },
        timeout=12,
    )
    res.raise_for_status()
    text = res.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    return _parse_ai_questions(text)


def _compose_grounded_questions(
    movie_title: str,
    context: dict[str, Any],
    *,
    count: int,
    difficulty: str,
) -> list[dict[str, Any]]:
    """Generate defensible questions restricted strictly to verified TMDB/feature metadata facts."""
    diff = difficulty if difficulty in VALID_QUIZ_DIFFICULTIES else "medium"
    genres = [str(g) for g in (context.get("genres") or []) if g]
    themes = [str(t) for t in (context.get("themes") or []) if t]
    characters = [str(c) for c in (context.get("characters") or []) if c]
    directors = [str(d) for d in (context.get("directors") or []) if d]
    release_year = context.get("release_year")
    overview = str(context.get("overview") or "").strip()

    candidates: list[dict[str, Any]] = []

    if overview:
        snippet = overview.split(".")[0].strip()
        if len(snippet) >= 20:
            candidates.append(
                {
                    "question_text": f"Which premise matches the official TMDB synopsis of {movie_title}?",
                    "options": [
                        snippet[:200],
                        "A retired chef enters an underground pastry championship in Paris.",
                        "Two rival lighthouse keepers discover a sunken Victorian submarine.",
                        "A high-school marching band accidentally books a world stadium tour.",
                    ],
                    "correct_index": 0,
                    "explanation": f"Verified TMDB overview for {movie_title}: {snippet[:200]}.",
                    "evidence": f"TMDB overview: {snippet[:200]}",
                    "difficulty": diff,
                    "category": "plot_details",
                }
            )

    if themes:
        lead_theme = themes[0]
        distractors = ["Slapstick workplace comedy", "Sports underdog tournament", "Musical stage rivalry"]
        opts = [lead_theme, *distractors]
        candidates.append(
            {
                "question_text": f"Which verified thematic tag is associated with {movie_title}?",
                "options": opts,
                "correct_index": 0,
                "explanation": f"Movie features metadata records '{lead_theme}' as a core theme of {movie_title}.",
                "evidence": f"Verified movie_features theme: {lead_theme}",
                "difficulty": diff,
                "category": "narrative_structure",
            }
        )

    if directors:
        director_name = directors[0]
        distractor_dirs = [d for d in ("Wes Anderson", "Greta Gerwig", "Taika Waititi", "Damien Chazelle") if d != director_name][:3]
        candidates.append(
            {
                "question_text": f"Which filmmaker is credited as director on {movie_title}?",
                "options": [director_name, *distractor_dirs],
                "correct_index": 0,
                "explanation": f"Verified credits list {director_name} as director of {movie_title}.",
                "evidence": f"Verified credits director: {director_name}",
                "difficulty": diff,
                "category": "filmmaking_decisions",
            }
        )

    if characters:
        char_name = characters[0]
        candidates.append(
            {
                "question_text": f"Which credited role or cast member appears in {movie_title}?",
                "options": [
                    char_name,
                    "Inspector Barnaby Vance (uncredited stage cameo)",
                    "Captain Aurelia Frost (animated series spin-off)",
                    "Professor Gideon Lark (documentary narrator)",
                ],
                "correct_index": 0,
                "explanation": f"Verified cast credits for {movie_title} include {char_name}.",
                "evidence": f"Verified cast credit: {char_name}",
                "difficulty": diff,
                "category": "character_relationships",
            }
        )

    if genres:
        genre_combo = " & ".join(genres[:2])
        candidates.append(
            {
                "question_text": f"Which TMDB genre pairing classifies {movie_title}?",
                "options": [
                    genre_combo,
                    "Silent Slapstick & Vaudeville",
                    "Nature Documentary & Travelogue",
                    "Stand-Up Special & Variety Show",
                ],
                "correct_index": 0,
                "explanation": f"Verified TMDB genres for {movie_title}: {genre_combo}.",
                "evidence": f"Verified TMDB genres: {genre_combo}",
                "difficulty": "hard" if diff == "mixed" else diff,
                "category": "attentive_details",
            }
        )

    if release_year:
        yr = int(release_year)
        candidates.append(
            {
                "question_text": f"In what theatrical release year did {movie_title} premiere?",
                "options": [str(yr), str(yr - 4), str(yr + 3), str(yr - 9)],
                "correct_index": 0,
                "explanation": f"Verified TMDB metadata lists {movie_title}'s release year as {yr}.",
                "evidence": f"Verified TMDB release_year: {yr}",
                "difficulty": diff,
                "category": "attentive_details",
            }
        )

    valid: list[dict[str, Any]] = []
    for cand in candidates:
        cleaned = validate_question_payload(cand)
        if cleaned and cleaned.get("evidence"):
            valid.append(cleaned)
        if len(valid) >= count:
            break
    return valid


def _load_movie_context(tmdb_id: int, movie_title: str) -> dict[str, Any]:
    feat = get_movie_feature(tmdb_id, "movie")
    if feat:
        return {
            "title": feat.get("title") or movie_title,
            "release_year": feat.get("release_year"),
            "overview": feat.get("overview", ""),
            "genres": [g["name"] for g in (feat.get("genres") or []) if isinstance(g, dict) and g.get("name")],
            "themes": feat.get("themes") or feat.get("keywords") or [],
            "directors": [
                d.get("name")
                for d in (feat.get("directors") or [])
                if isinstance(d, dict) and d.get("name")
            ],
            "characters": [
                c.get("character") or c.get("name")
                for c in (feat.get("cast") or [])[:5]
                if isinstance(c, dict) and (c.get("character") or c.get("name"))
            ],
        }
    if has_app_context() and str(current_app.config.get("TMDB_ACCESS_TOKEN", "") or "").strip():
        try:
            details = tmdb_service.get_movie_details(tmdb_id, append_to_response="credits")
            credits = details.get("credits") or {}
            rel_date = str(details.get("release_date") or "")
            rel_year = int(rel_date[:4]) if len(rel_date) >= 4 and rel_date[:4].isdigit() else None
            return {
                "title": details.get("title") or movie_title,
                "release_year": rel_year,
                "overview": details.get("overview", ""),
                "genres": [g["name"] for g in (details.get("genres") or []) if isinstance(g, dict) and g.get("name")],
                "themes": [],
                "directors": [
                    c.get("name")
                    for c in (credits.get("crew") or [])
                    if isinstance(c, dict) and c.get("job") == "Director" and c.get("name")
                ][:2],
                "characters": [
                    c.get("character") or c.get("name")
                    for c in (credits.get("cast") or [])[:5]
                    if isinstance(c, dict) and (c.get("character") or c.get("name"))
                ],
            }
        except Exception:
            pass
    return {
        "title": movie_title,
        "release_year": None,
        "overview": "",
        "genres": [],
        "themes": [],
        "directors": [],
        "characters": [],
    }


def ensure_questions_for_movies(
    selected_movies: list[dict[str, Any]],
    *,
    target_count: int = 5,
    difficulty: str = "mixed",
) -> list[dict[str, Any]]:
    """Return `target_count` approved questions for selected_movies, generating missing ones."""
    tmdb_ids = [int(m["tmdb_id"]) for m in selected_movies]
    existing = find_approved_questions_for_movies(
        tmdb_ids, media_type="movie", difficulty=difficulty, limit=target_count * 3
    )

    if len(existing) < target_count:
        per_movie_need = max(2, (target_count - len(existing) + len(selected_movies) - 1) // len(selected_movies))
        for movie in selected_movies:
            tid = int(movie["tmdb_id"])
            title = str(movie.get("title") or f"Movie #{tid}")
            context = _load_movie_context(tid, title)
            if not context.get("release_year") and movie.get("release_year"):
                context["release_year"] = movie.get("release_year")
            prompt = _build_question_prompt(title, context, count=per_movie_need, difficulty=difficulty)

            verified_ai: list[dict[str, Any]] = []
            unverified_ai: list[dict[str, Any]] = []
            ai_source = "tmdb_grounded"
            primary, fallback = ai_provider_service.get_provider_priority()
            provider_map = {"gemini": _call_gemini_questions, "groq": _call_groq_questions}
            provider_order = [primary] + ([fallback] if fallback and fallback != "none" and fallback != primary else [])
            for idx, pname in enumerate(provider_order):
                fn = provider_map.get(pname)
                if fn is None:
                    continue
                if ai_provider_service.is_provider_in_cooldown(pname):
                    ai_provider_service.record_fallback_used()
                    continue
                t0 = time.perf_counter()
                try:
                    raw_qs = fn(prompt)
                    valid_qs = [v for v in (validate_question_payload(q) for q in raw_qs) if v]
                    rejected_count = max(0, len(raw_qs) - len(valid_qs))
                    if rejected_count:
                        ai_provider_service.record_quiz_validation_rejections(rejected_count)
                    ai_provider_service.record_provider_success(
                        pname,
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        task_type="quiz",
                    )
                    if valid_qs:
                        ai_source = pname
                        for q in valid_qs:
                            if _verify_ai_question_evidence(q, context):
                                verified_ai.append(q)
                            else:
                                unverified_ai.append(q)
                        break
                except Exception as exc:
                    cat = ai_provider_service.record_provider_failure(
                        pname,
                        exc,
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        task_type="quiz",
                    )
                    if idx + 1 < len(provider_order):
                        ai_provider_service.record_fallback_used()
                    logger.warning(
                        "Quiz AI question provider failed; trying fallback",
                        extra={"provider": pname, "error_type": type(exc).__name__, "error_category": cat},
                    )

            # Persist unverified AI questions as pending (never enter active matches!)
            if unverified_ai:
                save_questions(
                    tmdb_id=tid,
                    media_type="movie",
                    title=title,
                    questions=unverified_ai,
                    source=ai_source,
                    status="pending",
                    validation_status="unverified_evidence",
                    evidence_source=ai_source,
                    related_tmdb_ids=tmdb_ids,
                )

            if verified_ai:
                save_questions(
                    tmdb_id=tid,
                    media_type="movie",
                    title=title,
                    questions=verified_ai,
                    source=ai_source,
                    status="approved",
                    validation_status="ai_verified",
                    evidence_source=ai_source,
                    related_tmdb_ids=tmdb_ids,
                )

            # Top up with strictly verified TMDB/feature metadata facts if needed
            if len(verified_ai) < per_movie_need:
                grounded = _compose_grounded_questions(
                    title,
                    context,
                    count=per_movie_need - len(verified_ai),
                    difficulty=difficulty,
                )
                if grounded:
                    save_questions(
                        tmdb_id=tid,
                        media_type="movie",
                        title=title,
                        questions=grounded,
                        source="tmdb_grounded",
                        status="approved",
                        validation_status="metadata_verified",
                        evidence_source="tmdb_metadata",
                        related_tmdb_ids=tmdb_ids,
                    )

        existing = find_approved_questions_for_movies(
            tmdb_ids, media_type="movie", difficulty=difficulty, limit=target_count * 3
        )

    # Deduplicate by question_id
    deduped: list[dict[str, Any]] = []
    seen_qids: set[str] = set()
    for q in existing:
        qid = q.get("question_id")
        if qid and qid not in seen_qids:
            seen_qids.add(qid)
            deduped.append(q)

    random.shuffle(deduped)
    return deduped[:target_count]
