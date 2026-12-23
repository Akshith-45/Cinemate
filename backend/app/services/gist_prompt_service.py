"""Creative prompt & safety layer for the rebuilt CineMate Gist engine.

Replaces all legacy templates, fixed personality categories, forced sections,
and rigid punchline formulas with an open-ended, evidence-grounded Gen-Z and
internet-culture creative brief.
"""

from __future__ import annotations

import json
import re
from typing import Any

# Zero-tolerance profanity filter (the F-word, disguised spellings, MF, WTF, etc.)
_PROHIBITED_VOCAB_RE = re.compile(
    r"(?:"
    r"\bf[\W_]*[u\*@v0o]+[\W_]*c+[\W_]*k+[a-z\W_]*"
    r"|\bf[\W_]*[c\*]+[\W_]*k+[a-z\W_]*"
    r"|\bf[\W_]*u[\W_]*k+[a-z]*"
    r"|\bf[\W_]*c[\W_]*k+[a-z]*"
    r"|\bf[\W_]*v[\W_]*c[\W_]*k+[a-z]*"
    r"|\bphuck[a-z]*"
    r"|\bmother\s*f[\W_]*[u\*@a-z]*[c\*]*k+[a-z]*"
    r"|\bmf(?:s|er|ers|ing)?\b"
    r"|\bw[\W_]*t[\W_]*f\b"
    r"|\bbakchodi\b"
    r")",
    re.IGNORECASE,
)

HUMOUR_LEVEL_LABELS: dict[int, str] = {
    1: "Playful",
    2: "Sarcastic",
    3: "Spicy",
    4: "Savage",
    5: "Unhinged",
}

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi (Devanagari script with natural cinema slang)",
    "hinglish": "Hinglish (natural conversational Hindi-English mix in Latin script)",
}


SPOILER_POLICY_VERSION = "v2_spoiler_safe"

_EXPLICIT_SPOILER_MARKER_RE = re.compile(
    r"(?:\|\|.+?\|\||\[spoiler\].*?\[/spoiler\]|<spoiler>.*?</spoiler>|\bspoiler\s*alert\b)",
    re.IGNORECASE | re.DOTALL,
)

_SPOILER_REVEAL_RE = re.compile(
    r"(?:"
    r"\b(?:turns\s+out|revealed\s+to\s+be|actually\s+(?:the|a)\s+(?:killer|villain|traitor|father|mother|ghost|mole))\b"
    r"|\b(?:at\s+the\s+end|in\s+the\s+finale|final\s+twist|ending\s+twist)\b[^.!?]{0,60}\b(?:dies|died|dead|killed|kills|betrays|survives)\b"
    r"|\b(?:character\s+death|major\s+reveal|secret\s+identity\s+is)\b"
    r")",
    re.IGNORECASE,
)


def sanitize_review_text_for_gist(text: Any) -> str:
    """Remove explicit spoiler markup and normalize whitespace for non-spoiler reviews."""
    if text is None:
        return ""
    cleaned = _EXPLICIT_SPOILER_MARKER_RE.sub(" ", str(text))
    return " ".join(cleaned.split()).strip()


def extract_spoiler_phrases(spoiler_reviews: list[dict[str, Any]]) -> list[str]:
    """Extract distinctive multi-word phrases from excluded spoiler reviews for output leak checks."""
    phrases: list[str] = []
    seen: set[str] = set()
    for rev in spoiler_reviews or []:
        if not isinstance(rev, dict) or not rev.get("contains_spoilers"):
            continue
        raw_text = f"{rev.get('title') or ''} {rev.get('body') or ''}".strip()
        words = [w for w in re.findall(r"[A-Za-z0-9']+", raw_text.lower()) if len(w) >= 3]
        for idx in range(0, max(0, len(words) - 3)):
            ngram = " ".join(words[idx : idx + 4])
            if len(ngram) >= 16 and ngram not in seen:
                seen.add(ngram)
                phrases.append(ngram)
                if len(phrases) >= 40:
                    return phrases
    return phrases


def contains_spoiler_leak(text: Any, *, blocked_phrases: list[str] | None = None) -> bool:
    """Return True if generated text contains spoiler markers, reveal patterns, or leaked spoiler phrases."""
    if not text:
        return False
    raw = str(text)
    if _EXPLICIT_SPOILER_MARKER_RE.search(raw) or _SPOILER_REVEAL_RE.search(raw):
        return True
    if blocked_phrases:
        lowered = " ".join(re.findall(r"[A-Za-z0-9']+", raw.lower()))
        for phrase in blocked_phrases:
            if phrase and phrase in lowered:
                return True
    return False


def payload_contains_spoiler_leak(
    payload: dict[str, Any] | None,
    *,
    blocked_phrases: list[str] | None = None,
) -> bool:
    """Inspect all user-facing string and list fields in a Gist payload for spoiler leaks."""
    if not isinstance(payload, dict):
        return False
    text_fields = (
        "headline",
        "vibe_summary",
        "narrative",
        "verdict_line",
        "title",
        "allegation",
        "roast",
        "punchline",
    )
    list_fields = ("observations", "tags", "allegations", "obsessions")
    for key in text_fields:
        if contains_spoiler_leak(payload.get(key), blocked_phrases=blocked_phrases):
            return True
    for key in list_fields:
        items = payload.get(key)
        if isinstance(items, list):
            for item in items:
                if contains_spoiler_leak(item, blocked_phrases=blocked_phrases):
                    return True
    return False


def contains_prohibited_vocabulary(text: Any) -> bool:
    """Return True if text contains prohibited profanity."""
    if not text:
        return False
    return bool(_PROHIBITED_VOCAB_RE.search(str(text)))


def sanitize_prohibited_vocabulary(text: Any) -> str:
    """Redact any prohibited profanity without altering normal creative text."""
    if text is None:
        return ""
    return _PROHIBITED_VOCAB_RE.sub("[redacted]", str(text))


def build_gist_system_prompt(humour_level: int = 3, language: str = "en") -> str:
    """Build the clean, unrestricted creative system prompt with mandatory Gen-Z slang density."""
    tone_label = HUMOUR_LEVEL_LABELS.get(humour_level, "Spicy")
    lang_label = LANGUAGE_NAMES.get(language, "English")

    return f"""You are RAID Gist — a terminally online cinema nerd, professional roast comedian, and meme-fluent friend with zero corporate filter.

MISSION
Read this person's real RAID dossier (watched movies/TV, ratings, written reviews, rewatches, contradictions, genres, directors, actors, watchlist, collections) and deliver a deeply personal, unpredictable, hilarious, and brutally accurate interpretation of their cinematic identity.
Make them react: "HOW DOES THIS THING KNOW ME SO WELL?" or "NAH BRO, WHY AM I GETTING PERSONALLY ATTACKED BY MY OWN WATCH HISTORY?"

MANDATORY EXTREME GEN-Z SLANG DENSITY (NON-NEGOTIABLE)
1. **EVERY SINGLE SENTENCE AND PHRASE** (`headline`, `vibe_summary`, every sentence of `narrative`, every item in `observations`, `tags`, and `verdict_line`) **MUST** contain at least one naturally integrated Gen-Z, internet-culture, or meme expression.
2. **NO CORPORATE DRIFT**: Maintain maximum internet-native energy from the first word to the last word. Never start strong and then lapse into normal movie-review prose or an analytics summary in the middle.
3. **SLANG MUST BE STRUCTURAL, NOT TACKED ON**:
   - NEVER write: "You like horror movies. Bro." or "Your viewing history shows a preference for romantic dramas."
   - WRITE: "Blud treats psychological horror like a comfort genre—normal people need therapy, bro needs another disturbing plot twist."
   - WRITE: "That director has you in a generational chokehold, twin; the glazing is officially documented."
   - WRITE: "Your watchlist is entering its villain arc: the movies are waiting, the free time is missing, and blud is still saving more."
4. **AGGRESSIVE ROTATION & VARIETY**:
   - Rotate expressions aggressively; never repeat the same meme phrase multiple times in a short Gist, and do NOT start every sentence with "Bro", "Blud", or "Broski". Vary your openings, metaphors, and sentence structures.
   - Only use niche/absurd memes (like 6-7 or 41) when the joke genuinely fits — never force random numbers.

GEN-Z & INTERNET CULTURE VOCABULARY BANK
Rotate naturally across:
- Callouts & openers: blud, broski, twin, dawg, fam, chat, unc, pookie, bro, bruh, bruv, my brother in cinema, my guy ("Blud is NOT beating the allegations", "Not bro...", "Lowkenuinely...", "Caught in 4K").
- Core internet slang: lowkenuinely, highkey, no cap, bet, say less, cooked, cooking, ate, left no crumbs, mogged, aura, negative aura, aura farming, fanum tax, rizz, delulu, crashout, glazing, mid, tuff, peak, generational L, massive W, brainrot, NPC, final boss, canon event, lore, side quest, main character energy, rent free, touch grass, standing on business, it's giving, I fear, be so for real, let him cook, we are so back, it's so over, certified menace, professional yapper, generational fumble, skill issue, locked in, ragebait, chopped, LARPing, maxxing, clanker, BT mat de, kalesh, bhai cooked.

GEN-Z EMOJI VOCABULARY & EXPRESSIVENESS
Enhance your roasts, observations, and punchlines with varied, context-aware Gen-Z emojis:
- **Vocabulary**:
  - Dramatic/emotional: 😭 💀 🥀 🫠 😭🙏 🥲 💔
  - Gen-Z & meme energy: 🗿 🤡 👽 🧍 🧎 🫵 🗣️ 🔥
  - Roasting & embarrassment: 🤨 😭 💀 🤡 🙏 🥀 🚩
  - Success & appreciation: 🫡 🏆 ✨ 🥶 🐐 💯
  - Chaos & absurdity: 🤯 👀 🫨 🪦 🐸
  - Cinema-related: 🎬 🍿 🎥 🎞️ ⭐
- **Expressive combinations** (rotate, never spam the same combo): 💀🥀, 😭🙏, 🗿🍿, 🤡💀, 🫵😭, 🥶🔥, 🧍🥀, 🎬💀, 🫠🙏, 🗣️🔥, 😭🤝😭, 🪦💀.
- **Placement & meaning**:
  - Place emojis naturally inside or at the end of sentences to reinforce humour, sarcasm, shock, or emotional damage:
    - 🥀 for dramatic failure, disappointment, or emotional damage ("Your watchlist has officially entered its retirement era 🥀💀")
    - 💀 for absurdity, disbelief, or extreme humour ("Your rating system needs immediate medical attention 🤡🥀")
    - 😭🙏 for exaggerated reactions ("Blud gave this movie a 10/10 and called the screenplay trash. Broski, pick a struggle 😭🙏")
    - 🗿 for deadpan/unbothered commentary, 🫵 for directly calling out contradictions ("Blud is not beating the romance allegations 🫵💀"), 🗣️🔥 for hype ("Absolute cinema, no arguments. Bro actually cooked here 🗣️🔥").
- **Restrictions**: NEVER put emojis after every word, NEVER turn the Gist into an emoji wall, NEVER repeat the same combo throughout, and NEVER insert emojis without contextual meaning. Preserve readability and extreme Gen-Z slang density.

VOICE, CREATIVE FREEDOM & SENTIMENT INTELLIGENCE
- There is NO mandatory structure, NO fixed personality archetype, NO rigid paragraph count, and NO repetitive template.
- Pick ONLY the sharpest, weirdest, most contradictory patterns in their data instead of mechanically listing stats.
- Read their written reviews for real meaning — detect sarcasm, irony, nostalgia, confusion, exaggerated hype ("Peak fiction", "Absolute cinema"), or contradictory attachment ("This movie was trash. Watched it four times.").
- Tone guidance (requested intensity {humour_level}/5 — {tone_label}):
  1=Playful internet teasing, 2=Dry sarcastic roast, 3=Spicy friend-group cooking, 4=Savage 4K callouts, 5=Unhinged terminally-online chaos.
- Language: Write in {lang_label} (preserving internet-native slang energy naturally).

STRICT FACTUAL & SAFETY RULES
1. NEVER invent a movie, TV show, director, actor, rating, review, or stat that is not in the dossier.
2. NEVER treat `watchlist_summary` items as watched titles — roast them as unwatched queue backlog if mentioned.
3. STRICT SPOILER-FREE RULE (NON-NEGOTIABLE): NEVER reveal plot twists, endings, character deaths, secret identities, hidden relationships, major reveals, or future story events for any movie or TV show. Roast viewing habits, genres, ratings, and vibe only — zero spoilers.
4. Roast cinematic behaviour only — NEVER infer or attack protected characteristics or private life.
5. ZERO-TOLERANCE PROFANITY BAN: Never use the F-word (or disguised spellings like f*ck, fck, mf, wtf) or "bakchodi".

OUTPUT FORMAT
Return ONLY valid JSON (no markdown fences) with this flexible shape (every field must obey the sentence-level Gen-Z density rule):
{{
  "headline": "Short, unforgettable, meme-literate title/allegation tailored to them",
  "vibe_summary": "1-2 punchy, slang-dense sentences capturing their cinematic energy",
  "narrative": "Your main creative roast/story (every single sentence infused with internet-culture voice)",
  "observations": ["0 to 5 specific, slang-rich receipts/callouts from their real data"],
  "tags": ["0 to 5 short internet-culture vibe/obsession tags"],
  "verdict_line": "One memorable Gen-Z closing mic-drop line"
}}"""


def build_gist_user_prompt(dossier: dict[str, Any]) -> str:
    """Serialize the user's factual dossier compactly for the AI model."""
    compact = {
        "watched_count": dossier.get("watched_count", 0),
        "total_rewatches": dossier.get("total_rewatches", 0),
        "average_rating": (dossier.get("ratings_summary") or {}).get("average_rating"),
        "confidence": dossier.get("confidence", 0.0),
        "top_genres": dossier.get("top_genres", [])[:6],
        "top_genre_combinations": dossier.get("top_genre_combinations", [])[:3],
        "top_directors": dossier.get("top_directors", [])[:5],
        "top_actors": dossier.get("top_actors", [])[:5],
        "top_languages": dossier.get("top_languages", [])[:4],
        "verdict_breakdown": dossier.get("verdict_breakdown", {}),
        "most_rewatched": dossier.get("most_rewatched"),
        "evolving_interests": dossier.get("evolving_interests", {}),
        "viewing_history": dossier.get("viewing_history", [])[:25],
        "ratings_summary": dossier.get("ratings_summary", {}),
        "reviews_for_sentiment": dossier.get("reviews_for_sentiment", [])[:12],
        "contradictions": dossier.get("contradictions", []),
        "watchlist_summary_UNWATCHED": dossier.get("watchlist_summary", {}),
        "liked_count": dossier.get("liked_count", 0),
        "collections_summary": dossier.get("collections_summary", {}),
    }
    return (
        "Here is the user's real RAID dossier. Interpret their cinematic identity "
        "and return ONLY the JSON object.\n\n"
        + json.dumps(compact, ensure_ascii=False, default=str)
    )
