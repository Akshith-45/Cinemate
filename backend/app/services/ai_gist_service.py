"""Modular AI Gist generation interface and persistent cinematic Gist service (Phase 3.4)."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

import requests
from flask import current_app

from app.models.follow_model import is_following_user
from app.models.gist_model import get_user_gist, upsert_user_gist
from app.models.user_model import DEFAULT_PRIVACY_SETTINGS, USER_COLLECTION
from app.services import ai_provider_service
from app.services.personality_service import build_personality_evidence, compute_evidence_hash
from app.utils.errors import AuthorizationError, NotFoundError
from app.utils.validators import validate_object_id

logger = logging.getLogger(__name__)

GistProviderFn = Callable[[dict[str, Any], dict[str, Any] | None], dict[str, Any]]


def _coerce_user_id(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def build_gist_prompt(
    evidence: dict[str, Any],
    *,
    meme_context: dict[str, Any] | None = None,
) -> str:
    """Build a structured, evidence-grounded prompt for Gemini/Groq Gist generation."""
    meme_note = (
        f"Optional cultural context: {meme_context}"
        if meme_context
        else "No live meme-context feed is attached; write original humour without claiming any meme is currently trending."
    )
    return (
        "You are CineMate's chronically online, elite-cinephile Indian friend roasting a friend's watch history in the group chat.\n"
        "Voice: Elite cinephile ball knowledge × Indian internet culture × niche memes × natural Hinglish × sharp comedic timing.\n\n"
        "WRITING & COMEDY RULES:\n"
        "- Observations must be funny on their own. NEVER stack random slang ('cooked, delulu, aura, touch grass') or force Hinglish/Bollywood into every line.\n"
        "- English-only sentences, Hindi-only punchlines, or mixed Hinglish are all fine — pick whichever lands the joke best. Never translate an English joke into Hindi.\n"
        "- Use real cinema craft references ONLY when they genuinely fit the user's actual movies/directors/genres "
        "(auteur theory, nonlinear timelines, unreliable narrators, practical effects, long takes, pacing, subtext, cult classics).\n"
        "- Use emojis selectively as comedic punctuation (at most 1 in title, optionally 1 on punchline — never after every sentence, never inside receipts).\n"
        "- NEVER use corporate AI phrasing ('You demonstrate a strong appreciation for...').\n"
        "- Invent a fresh, specific personality title for this user — never lock users into generic templates.\n"
        "- STRICT RECEIPTS VS INTERPRETATION: Never invent a viewing habit, movie, director, actor, statistic, or trait. "
        "Keep 'evidence_highlights' strictly factual; put jokes/exaggerations in 'roast', 'allegation', 'allegations', 'red_flags', and 'punchline'.\n\n"
        "PROCESS:\n"
        "1. Analyse the strongest patterns, contradictions, directors, actors, rewatches, and verdicts in Factual Evidence.\n"
        "2. Pick the funniest defensible observation and build an unexpected comparison or deadpan roast with sharp timing.\n\n"
        "RETURN STRICT JSON with these keys:\n"
        "{\n"
        '  "title": "Unique cinematic personality title (optional 1 emoji)",\n'
        '  "allegation": "1-line hilarious lead cinematic allegation",\n'
        '  "roast": "2-3 sentence savage group-chat roast with cinephile precision",\n'
        '  "allegations": ["3 to 5 specific evidence-backed allegations"],\n'
        '  "red_flags": ["2 to 3 funny cinematic red flags grounded in their data"],\n'
        '  "green_flags": ["2 to 3 genuine cinematic green flags grounded in their data"],\n'
        '  "obsessions": ["2 to 4 actual cinematic obsessions from their watches/directors/genres/verdicts"],\n'
        '  "evidence_highlights": ["3 to 5 strictly factual receipts citing real titles, directors, actors, rewatches, or verdicts"],\n'
        '  "punchline": "One memorable final punchline"\n'
        "}\n\n"
        f"{meme_note}\n"
        f"Factual Evidence: {json.dumps(evidence, default=str)}"
    )


def _cinephile_angle_for_genre(genre: str) -> str:
    g = (genre or "").lower()
    if "thriller" in g or "mystery" in g:
        return "unreliable narrators and red-string conspiracy boards"
    if "science fiction" in g or "sci-fi" in g:
        return "nonlinear timelines and 40-minute YouTube ending-explained videos"
    if "drama" in g:
        return "slow-burn character studies and lingering close-ups of emotional devastation"
    if "action" in g:
        return "practical stunt choreography and 12-minute uncut set pieces"
    if "horror" in g:
        return "elevated dread, atmospheric sound design, and questioning every hallway shadow"
    if "romance" in g:
        return "yearning glances, soundtrack needle-drops, and fictional situationships"
    if "comedy" in g:
        return "deadpan comedic timing and comfort-watch chaos"
    if "crime" in g:
        return "morally grey anti-heroes and inevitable third-act betrayals"
    if "animation" in g:
        return "hand-crafted visual worldbuilding disguised as 'just a weekend watch'"
    return "deep-cut visual motifs and third-act payoffs"


def _compose_dynamic_gist_from_evidence(
    evidence: dict[str, Any],
    *,
    meme_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compose a strictly evidence-grounded, creatively varied Gist without external LLM calls."""
    if evidence.get("insufficient_activity"):
        watched = int(evidence.get("watched_count", 0))
        return {
            "status": "insufficient_activity",
            "title": "Abhi Trailer Chal Raha Hai (Insufficient Watch History)",
            "allegation": "Not enough watch history on record yet to press charges.",
            "roast": (
                f"You currently have {watched} watched title(s) on CineMate — "
                "even a CBI inquiry needs more than one clue before opening a file."
            ),
            "allegations": [],
            "red_flags": [],
            "green_flags": [],
            "obsessions": [],
            "evidence_highlights": [f"Watched titles logged: {watched}"],
            "punchline": (
                f"You currently have {watched} watched title(s) on CineMate — "
                "log a few more watches and ratings so we can roast your actual taste fairly."
            ),
            "provider_used": "evidence_fallback",
            "ai_mode": "phase_3_4_deterministic",
            "meme_context_used": False,
        }

    top_genres = evidence.get("top_genres") or []
    top_combos = evidence.get("top_genre_combinations") or []
    top_directors = evidence.get("top_directors") or []
    top_actors = evidence.get("top_actors") or []
    most_rewatched = evidence.get("most_rewatched")
    sample_titles = evidence.get("sample_watched_titles") or []
    verdicts = evidence.get("verdict_distribution") or {}
    avg_rating = evidence.get("average_rating")
    ratings_count = int(evidence.get("ratings_count", 0))
    watched_count = int(evidence.get("watched_count", 0))
    total_rewatches = int(evidence.get("total_rewatches", 0))
    niche_ratio = float(evidence.get("niche_ratio", 0.0))
    mainstream_ratio = float(evidence.get("mainstream_ratio", 0.0))
    evolving = evidence.get("evolving_interests") or {}
    rising_genres = evolving.get("rising_genres") or []

    lead_genre = top_genres[0]["name"] if top_genres else "Eclectic"
    second_genre = top_genres[1]["name"] if len(top_genres) > 1 else None
    lead_combo = top_combos[0]["combo"] if top_combos else lead_genre
    lead_director = top_directors[0]["name"] if top_directors else None
    lead_actor = top_actors[0]["name"] if top_actors else None
    top_verdict = max(verdicts.items(), key=lambda kv: kv[1])[0] if verdicts else None
    craft_hook = _cinephile_angle_for_genre(lead_genre)

    # Distinct comedic persona & title forged from the user's dominant real signal
    if lead_director and top_directors[0]["count"] >= 2:
        last_name = lead_director.split()[-1]
        title = f"{last_name.upper()} KA UNPAID CINEMATIC LAWYER 💀"
        lead_allegation = (
            f"Logged {top_directors[0]['count']} {lead_director} films and already acts like their personal PR retainer."
        )
        roast = (
            f"{lead_director} ne film banayi, tumne poori personality bana li. "
            "At this point even a post-credits logo probably feels like a personal text to you. "
            "Ek aur rewatch kiya toh studio wale annual appraisal bhej denge."
        )
    elif most_rewatched and most_rewatched["watch_count"] >= 3:
        title = f"RELATIONSHIP STATUS: '{most_rewatched['title'].upper()}' 🫡"
        lead_allegation = (
            f"Rewatched '{most_rewatched['title']}' {most_rewatched['watch_count']} times instead of clearing the watchlist."
        )
        roast = (
            f"Going back to '{most_rewatched['title']}' {most_rewatched['watch_count']} times is not 'studying the pacing' — "
            "you're maintaining a long-distance relationship with a timeline. "
            "Half the runtime is probably muscle memory by now, yet you still lock in like it's opening night."
        )
    elif niche_ratio >= 0.6 and avg_rating is not None and avg_rating <= 6.5:
        title = "LETTERBOXD MUTUALS' WORST NIGHTMARE 🗿"
        lead_allegation = (
            f"{int(round(niche_ratio * 100))}% niche picks with a {avg_rating}/10 average — watches cinema like a strict festival jury."
        )
        roast = (
            "Someone calls a mainstream blockbuster fun and you immediately start lecturing about subtext and framing. "
            f"A {avg_rating}/10 average means even good movies leave your profile looking like they failed a viva."
        )
    elif len(top_genres) >= 3 and top_genres[0]["count"] <= max(2, watched_count // 3):
        title = "THE ALGORITHM'S PERSONAL VILLAIN 🫠"
        lead_allegation = (
            f"Your watch history has no character arc — just {', '.join(g['name'] for g in top_genres[:3])} mood whiplash."
        )
        roast = (
            f"One night you're locked into {craft_hook}, next minute you're queuing {second_genre or 'chaos'} like it's a government-sponsored coping mechanism. "
            "Bro's algorithm doesn't need recommendations, it needs a background verification."
        )
    elif mainstream_ratio >= 0.75:
        title = f"{lead_genre.upper()} MASS CINEMA FINAL BOSS 🍿"
        lead_allegation = (
            f"{int(round(mainstream_ratio * 100))}% mainstream hits — shows up strictly for {craft_hook} and zero apologies."
        )
        roast = (
            "Three-hour slow burns where two characters stare at a wall? Hard pass. "
            f"Give you {craft_hook} with full theatre-level volume and suddenly you're levitating on a Tuesday night."
        )
    else:
        title = f"THE {lead_combo.upper()} CONSPIRACY MERCHANT 🎬"
        lead_allegation = (
            f"Hooked on {lead_combo} — normal people watch movies, you audit {craft_hook}."
        )
        roast = (
            f"{watched_count} titles in and you're treating {lead_combo} like an open CBI case file. "
            "A background character blinks twice and you've already drafted three theories before the interval."
        )

    allegations: list[str] = []

    if top_genres:
        genre_summary = ", ".join(f"{g['name']} ({g['count']})" for g in top_genres[:3])
        if second_genre:
            allegations.append(
                f"Between {genre_summary}, your queue swings from {craft_hook} straight into {_cinephile_angle_for_genre(second_genre)}."
            )
        else:
            allegations.append(
                f"Ek baar {lead_genre} pasand aa gaya toh {genre_summary} ko poora loop pe chala diya."
            )

    if sample_titles:
        titles_str = " and ".join(f"'{t}'" for t in sample_titles[:2])
        allegations.append(
            f"Jumping from {titles_str} exposes classic 'one quick movie at 1 AM' energy that ends with reading trivia at 3:30."
        )

    if avg_rating is not None and ratings_count > 0:
        if avg_rating >= 8.5:
            allegations.append(
                f"Sitting at {avg_rating}/10 across {ratings_count} rated titles — sabko masterpiece baant rahe ho, tough critic banna optional tha kya?"
            )
        elif avg_rating <= 5.5:
            allegations.append(
                f"Handing out a {avg_rating}/10 average across {ratings_count} titles — itna strict toh board exam ka invigilator bhi nahi hota."
            )
        else:
            allegations.append(
                f"Keeping a calm {avg_rating}/10 average across {ratings_count} titles while silently judging everyone else's top 4."
            )

    if lead_actor:
        allegations.append(
            f"{lead_actor} shows up {top_actors[0]['count']} time(s) in your rotation; casting directors aren't even that loyal."
        )

    if rising_genres:
        allegations.append(
            f"Lately you pivoted toward {', '.join(rising_genres[:2])} — either a character development arc or a brand new hyperfixation."
        )
    elif niche_ratio >= 0.5:
        allegations.append(
            f"{int(round(niche_ratio * 100))}% lesser-known picks in your catalog — someone mentions a blockbuster and you immediately bring up pacing."
        )

    if len(allegations) < 3:
        allegations.append(
            f"With {watched_count} watched title(s) and {int(evidence.get('reviews_count', 0))} review(s), your CineMate receipts already expose your weekend priorities."
        )
    allegations = allegations[:5]

    red_flags: list[str] = []
    if most_rewatched:
        red_flags.append(f"Rewatched '{most_rewatched['title']}' {most_rewatched['watch_count']}x instead of touching the watchlist")
    if len(top_genres) == 1 or (top_genres and top_genres[0]["count"] >= max(2, watched_count // 2)):
        red_flags.append(f"Severe {lead_genre} tunnel vision ({top_genres[0]['count']} titles)")
    if avg_rating is not None and avg_rating >= 8.5:
        red_flags.append(f"{avg_rating}/10 rating inflation — everything cannot be a career-defining masterpiece")
    elif avg_rating is not None and avg_rating <= 5.5:
        red_flags.append(f"{avg_rating}/10 average — zero mercy for harmless popcorn cinema")
    if not red_flags:
        red_flags.append("Says 'last movie' after midnight and still checks trivia during credits")

    green_flags: list[str] = []
    if lead_director:
        green_flags.append(f"Tracks filmmakers deliberately ({lead_director})")
    if int(evidence.get("reviews_count", 0)) > 0:
        green_flags.append(f"Writes actual reviews ({int(evidence.get('reviews_count', 0))} logged) instead of silent lurking")
    if niche_ratio >= 0.35:
        green_flags.append(f"Digs beyond obvious hits ({round(niche_ratio * 100)}% niche discoveries)")
    if second_genre:
        green_flags.append(f"Balances {lead_genre} with {second_genre}")
    if not green_flags:
        green_flags.append(f"Steady cinema commitment ({watched_count} watched titles)")

    obsessions: list[str] = []
    if lead_director:
        obsessions.append(f"Director: {lead_director} ({top_directors[0]['count']}x)")
    if top_genres:
        obsessions.append(f"Genre: {lead_genre} ({top_genres[0]['count']} titles)")
    if lead_actor:
        obsessions.append(f"Actor: {lead_actor} ({top_actors[0]['count']}x)")
    if most_rewatched:
        obsessions.append(f"Rewatch loop: {most_rewatched['title']} ({most_rewatched['watch_count']}x)")
    if top_verdict:
        obsessions.append(f"Signature verdict: {top_verdict}")

    # Strictly factual receipts
    evidence_highlights: list[str] = [
        f"Watched: {watched_count} title(s), Rewatches: {total_rewatches}",
    ]
    if sample_titles:
        evidence_highlights.append(f"Watched titles: {', '.join(sample_titles[:4])}")
    if top_genres:
        evidence_highlights.append(
            f"Top genres: {', '.join(f'{g['name']} ({g['count']})' for g in top_genres[:3])}"
        )
    if verdicts:
        evidence_highlights.append(
            f"Verdicts: {', '.join(f'{k} ({v})' for k, v in list(verdicts.items())[:3])}"
        )

    if most_rewatched:
        punchline = (
            f"{int(evidence.get('titles_engaged', 0))} titles logged, {most_rewatched['watch_count']} trips back to "
            f"'{most_rewatched['title']}' — cinema isn't a hobby anymore, it's an alibi."
        )
    elif niche_ratio >= 0.6:
        punchline = (
            f"{round(niche_ratio * 100)}% niche, {round(mainstream_ratio * 100)}% mainstream — "
            f"you definitely pause {lead_genre} films just to admire the framing."
        )
    else:
        punchline = (
            f"{int(evidence.get('titles_engaged', 0))} titles deep, "
            f"{round(mainstream_ratio * 100)}% mainstream / {round(niche_ratio * 100)}% niche — "
            f"still loyal to {lead_genre}, zero regrets."
        )

    return {
        "status": "ready",
        "title": title,
        "allegation": lead_allegation,
        "roast": roast,
        "allegations": allegations,
        "red_flags": red_flags[:3],
        "green_flags": green_flags[:3],
        "obsessions": obsessions[:4],
        "evidence_highlights": evidence_highlights[:5],
        "punchline": punchline,
        "provider_used": "evidence_composer",
        "ai_mode": "phase_3_4_deterministic",
        "meme_context_used": bool(meme_context),
    }


def _validate_provider_gist(raw: Any, provider_name: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"Provider '{provider_name}' returned non-dict payload.")
    title = str(raw.get("title") or "").strip()
    allegations = [str(a).strip() for a in (raw.get("allegations") or []) if str(a).strip()]
    punchline = str(raw.get("punchline") or "").strip()
    if not title or len(allegations) < 3 or len(allegations) > 5 or not punchline:
        raise ValueError(f"Provider '{provider_name}' returned incomplete Gist fields.")

    allegation = str(raw.get("allegation") or allegations[0]).strip()
    roast = str(raw.get("roast") or " ".join(allegations[:2])).strip()
    red_flags = [str(x).strip() for x in (raw.get("red_flags") or []) if str(x).strip()][:4]
    green_flags = [str(x).strip() for x in (raw.get("green_flags") or []) if str(x).strip()][:4]
    obsessions = [str(x).strip() for x in (raw.get("obsessions") or []) if str(x).strip()][:5]
    evidence_highlights = [str(x).strip() for x in (raw.get("evidence_highlights") or []) if str(x).strip()][:5]

    return {
        "status": "ready",
        "title": title,
        "allegation": allegation,
        "roast": roast,
        "allegations": allegations,
        "red_flags": red_flags,
        "green_flags": green_flags,
        "obsessions": obsessions,
        "evidence_highlights": evidence_highlights,
        "punchline": punchline,
        "provider_used": provider_name,
        "ai_mode": "provider_adapter",
        "meme_context_used": bool(raw.get("meme_context_used", False)),
    }


def _parse_json_gist_text(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("AI provider response was not a JSON object.")
    return parsed


def _call_gemini_gist(
    evidence: dict[str, Any],
    meme_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    api_key = str(current_app.config.get("GEMINI_API_KEY", "") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    prompt = build_gist_prompt(evidence, meme_context=meme_context)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{ai_provider_service.DEFAULT_GEMINI_MODEL}:generateContent"
    res = requests.post(
        url,
        headers={"x-goog-api-key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
        },
        timeout=12,
    )
    res.raise_for_status()
    payload = res.json()
    text = (
        payload.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    return _parse_json_gist_text(text)


def _call_groq_gist(
    evidence: dict[str, Any],
    meme_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    api_key = str(current_app.config.get("GROQ_API_KEY", "") or "").strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not configured")
    prompt = build_gist_prompt(evidence, meme_context=meme_context)
    res = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": ai_provider_service.DEFAULT_GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.7,
        },
        timeout=12,
    )
    res.raise_for_status()
    payload = res.json()
    text = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
    return _parse_json_gist_text(text)


def generate_gist_from_evidence(
    evidence: dict[str, Any],
    *,
    providers: dict[str, GistProviderFn] | None = None,
    meme_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a Gist using configured provider adapters (Gemini primary, Groq fallback) or safe local composer."""
    if evidence.get("insufficient_activity"):
        return _compose_dynamic_gist_from_evidence(evidence, meme_context=meme_context)

    primary, fallback = ai_provider_service.get_provider_priority()
    provider_chain: list[str] = [primary]
    if fallback and fallback != "none" and fallback not in provider_chain:
        provider_chain.append(fallback)

    active_providers = providers if providers is not None else {
        "gemini": _call_gemini_gist,
        "groq": _call_groq_gist,
    }

    for idx, provider_name in enumerate(provider_chain):
        fn = active_providers.get(provider_name)
        if fn is None:
            continue
        if providers is None and ai_provider_service.is_provider_in_cooldown(provider_name):
            ai_provider_service.record_fallback_used()
            continue
        t0 = time.perf_counter()
        try:
            raw_result = fn(evidence, meme_context)
            validated = _validate_provider_gist(raw_result, provider_name)
            ai_provider_service.record_provider_success(
                provider_name,
                latency_ms=(time.perf_counter() - t0) * 1000,
                task_type="gist",
            )
            return validated
        except Exception as exc:
            cat = ai_provider_service.record_provider_failure(
                provider_name,
                exc,
                latency_ms=(time.perf_counter() - t0) * 1000,
                task_type="gist",
            )
            if idx + 1 < len(provider_chain):
                ai_provider_service.record_fallback_used()
            logger.warning(
                "Gist AI provider failed; trying next fallback",
                extra={"provider": provider_name, "error_type": type(exc).__name__, "error_category": cat},
            )

    ai_provider_service.record_fallback_used()
    return _compose_dynamic_gist_from_evidence(evidence, meme_context=meme_context)


def get_or_generate_gist(
    user_id: Any,
    *,
    force_regenerate: bool = False,
    providers: dict[str, GistProviderFn] | None = None,
    meme_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Retrieve stored Gist if evidence is unchanged, or regenerate and persist a new version."""
    uid = _coerce_user_id(user_id)
    evidence = build_personality_evidence(uid)
    evidence_hash = compute_evidence_hash(evidence)

    existing = get_user_gist(uid)
    if (
        existing is not None
        and not force_regenerate
        and existing.get("evidence_hash") == evidence_hash
    ):
        return {
            **existing,
            "regenerated": False,
            "planned_providers": {
                "primary": current_app.config.get("PRIMARY_AI_PROVIDER", "gemini"),
                "fallback": current_app.config.get("FALLBACK_AI_PROVIDER", "groq"),
            },
        }

    gist_payload = generate_gist_from_evidence(
        evidence,
        providers=providers,
        meme_context=meme_context,
    )
    saved = upsert_user_gist(
        uid,
        evidence_hash=evidence_hash,
        evidence_snapshot=evidence,
        gist_payload=gist_payload,
        confidence=float(evidence.get("confidence", 0.0)),
        insufficient_activity=bool(evidence.get("insufficient_activity", True)),
    )
    return {
        **saved,
        "regenerated": True,
        "planned_providers": {
            "primary": current_app.config.get("PRIMARY_AI_PROVIDER", "gemini"),
            "fallback": current_app.config.get("FALLBACK_AI_PROVIDER", "groq"),
        },
    }


def get_profile_gist(target_user_id: Any, *, viewer_user_id: Any) -> dict[str, Any]:
    """Retrieve a user's stored Gist for profile viewing with strict backend privacy checks."""
    from app.extensions import mongo

    target_oid = _coerce_user_id(target_user_id)
    viewer_oid = _coerce_user_id(viewer_user_id)

    db = mongo.get_db()
    target_doc = db[USER_COLLECTION].find_one({"_id": target_oid, "account_status": "active"})
    if not target_doc:
        raise NotFoundError(message="User not found.", code="USER_NOT_FOUND")

    is_owner = str(target_oid) == str(viewer_oid)
    privacy = {**DEFAULT_PRIVACY_SETTINGS, **(target_doc.get("privacy_settings") or {})}

    if not is_owner:
        visibility = privacy.get("profile_visibility", "public")
        if visibility == "private":
            raise AuthorizationError(
                message="This user's profile is private.",
                code="FORBIDDEN_PRIVATE_PROFILE",
            )
        if visibility == "followers" and not is_following_user(viewer_oid, target_oid):
            raise AuthorizationError(
                message="This user's Cinematic Gist is visible to followers only.",
                code="FORBIDDEN_FOLLOWERS_ONLY",
            )
        if not bool(privacy.get("show_gist", True)):
            raise AuthorizationError(
                message="This user's Cinematic Gist is private.",
                code="FORBIDDEN_PRIVATE_GIST",
            )

    # Never generate a new Gist on profile visit; read stored Gist only
    stored = get_user_gist(target_oid)
    if stored is None:
        return {"gist": None, "status": "not_generated"}

    raw_gist = dict(stored.get("gist") or {})
    # Never expose raw private movie activity or full evidence_snapshot on public profiles
    public_gist = {
        "status": raw_gist.get("status", "ready"),
        "title": raw_gist.get("title", ""),
        "allegation": raw_gist.get("allegation", ""),
        "roast": raw_gist.get("roast", ""),
        "allegations": list(raw_gist.get("allegations") or []),
        "red_flags": list(raw_gist.get("red_flags") or []),
        "green_flags": list(raw_gist.get("green_flags") or []),
        "obsessions": list(raw_gist.get("obsessions") or []),
        "evidence_highlights": list(raw_gist.get("evidence_highlights") or []),
        "punchline": raw_gist.get("punchline", ""),
    }
    return {
        "status": "insufficient_activity" if stored.get("insufficient_activity") else "ready",
        "gist": {
            "id": stored["id"],
            "user_id": stored["user_id"],
            "version": stored.get("version", 1),
            "confidence": stored.get("confidence", 0.0),
            "insufficient_activity": bool(stored.get("insufficient_activity", False)),
            "generated_at": stored.get("generated_at"),
            "gist": public_gist,
        },
    }
