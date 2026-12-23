"""CineBot optional movie-focused AI assistant for Groups and Communities (Part 5)."""

from __future__ import annotations

import re
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING

from app.extensions import mongo
from app.models import (
    COMMUNITIES_COLLECTION,
    CONVERSATIONS_COLLECTION,
    MESSAGES_COLLECTION,
    create_message_record,
    require_conversation_member,
    serialize_message,
)
from app.models.user_model import utc_now
from app.services.realtime_service import publish_chat_event
from app.utils.errors import AuthorizationError, ValidationError
from app.utils.validators import sanitize_plain_text

CINEBOT_SENDER_SUMMARY: dict[str, Any] = {
    "id": "cinebot",
    "username": "cinebot",
    "display_name": "CineBot",
    "is_bot": True,
}

_QUIZ_BANK: list[dict[str, Any]] = [
    {
        "question": "Which Christopher Nolan film uses Hans Zimmer's slowed-down 'Non, je ne regrette rien' motif for dream-layer transitions?",
        "options": ["Interstellar", "Inception", "Tenet", "Memento"],
        "correct_index": 1,
        "explanation": "Inception uses Edith Piaf's track slowed down as the brass kick motif across dream levels.",
    },
    {
        "question": "In Avengers: Endgame, which year do Tony Stark and Steve Rogers travel back to after the 2012 New York Tesseract heist goes wrong?",
        "options": ["1970", "1984", "1995", "2008"],
        "correct_index": 0,
        "explanation": "They travel to Camp Lehigh in 1970 to retrieve both the Space Stone and extra Pym Particles.",
    },
    {
        "question": "Who directed Parasite (2019), the first non-English-language film to win the Academy Award for Best Picture?",
        "options": ["Park Chan-wook", "Bong Joon-ho", "Lee Chang-dong", "Hirokazu Kore-eda"],
        "correct_index": 1,
        "explanation": "Bong Joon-ho directed and co-wrote Parasite, winning four Oscars including Best Picture.",
    },
    {
        "question": "In Dune (2021), what is the name of the desert planet that serves as the only source of melange (spice)?",
        "options": ["Caladan", "Giedi Prime", "Arrakis", "Kaitain"],
        "correct_index": 2,
        "explanation": "Arrakis (also known as Dune) is the harsh desert world home to giant sandworms and the Fremen.",
    },
    {
        "question": "Which sci-fi series features the Upside Down and Hawkins, Indiana?",
        "options": ["Dark", "From", "Stranger Things", "Severance"],
        "correct_index": 2,
        "explanation": "Stranger Things is set in Hawkins, Indiana, beginning with Will Byers' disappearance.",
    },
]

_RECOMMENDATION_CATALOG: dict[str, list[dict[str, Any]]] = {
    "sci-fi": [
        {"title": "Arrival", "year": "2016", "media_type": "movie", "tmdb_id": 329865, "reason": "Thoughtful linguistic sci-fi with emotional payoff."},
        {"title": "Dune: Part Two", "year": "2024", "media_type": "movie", "tmdb_id": 693134, "reason": "Massive theatrical world-building and score."},
        {"title": "Severance", "year": "2022", "media_type": "tv", "tmdb_id": 95396, "reason": "High-concept mystery thriller with razor-sharp pacing."},
    ],
    "thriller": [
        {"title": "Prisoners", "year": "2013", "media_type": "movie", "tmdb_id": 146233, "reason": "Relentless suspense and unforgettable performances."},
        {"title": "Parasite", "year": "2019", "media_type": "movie", "tmdb_id": 496243, "reason": "Genre-bending social thriller with tight twists."},
        {"title": "From", "year": "2022", "media_type": "tv", "tmdb_id": 124364, "reason": "Atmospheric mystery-horror series built for group theories."},
    ],
    "default": [
        {"title": "Interstellar", "year": "2014", "media_type": "movie", "tmdb_id": 157336, "reason": "Epic sci-fi drama great for watch parties and debate."},
        {"title": "Spider-Man: Across the Spider-Verse", "year": "2023", "media_type": "movie", "tmdb_id": 569094, "reason": "Kinetic animation and crowd-pleasing multiverse stakes."},
        {"title": "Game of Thrones", "year": "2011", "media_type": "tv", "tmdb_id": 1399, "reason": "Classic ensemble fantasy with endless lore discussions."},
    ],
}

_SPOILER_KEYWORDS = ("spoiler", "ending", "dies", "killed", "plot twist", "post-credits")


def is_cinebot_enabled_for_conversation(conv_doc: dict[str, Any]) -> bool:
    """Return True only when conversation is a group/channel with CineBot enabled."""
    conv_type = conv_doc.get("conversation_type")
    if conv_type == "direct":
        return False
    if conv_type == "group":
        return bool(conv_doc.get("cinebot_enabled", True))
    if conv_type == "channel":
        if conv_doc.get("cinebot_enabled") is False:
            return False
        comm_id = conv_doc.get("community_id")
        if comm_id:
            comm = mongo.get_db()[COMMUNITIES_COLLECTION].find_one({"_id": comm_id}, {"cinebot_enabled": 1})
            if comm is not None:
                return bool(comm.get("cinebot_enabled", True))
        return True
    return False


def detect_cinebot_command(content: str) -> tuple[str, str] | None:
    """Detect explicit @CineBot or slash command triggers without reacting to normal chat."""
    text = str(content or "").strip()
    if not text:
        return None

    lower = text.lower()
    for cmd in ("quiz", "recommend", "poll", "summary", "watchparty"):
        prefix = f"/{cmd}"
        if lower == prefix or lower.startswith(f"{prefix} "):
            return cmd, text[len(prefix):].strip()

    mention = re.search(r"@cinebot\b", text, flags=re.IGNORECASE)
    if mention:
        cleaned = re.sub(r"@cinebot\b", "", text, flags=re.IGNORECASE).strip(" :,-")
        return "chat", cleaned
    return None


def _pick_recommendations(arg: str) -> list[dict[str, Any]]:
    lower = (arg or "").lower()
    if any(k in lower for k in ("sci-fi", "scifi", "space", "future", "dune")):
        return _RECOMMENDATION_CATALOG["sci-fi"]
    if any(k in lower for k in ("thriller", "mystery", "horror", "suspense", "crime")):
        return _RECOMMENDATION_CATALOG["thriller"]
    return _RECOMMENDATION_CATALOG["default"]


def _build_conversation_summary(conversation_id: ObjectId) -> str:
    """Summarize only messages belonging to this exact authorized conversation."""
    db = mongo.get_db()
    rows = list(
        db[MESSAGES_COLLECTION]
        .find({"conversation_id": conversation_id, "deleted_at": None, "is_bot": {"$ne": True}})
        .sort([("_id", DESCENDING)])
        .limit(15)
    )
    if not rows:
        return "No recent member messages in this conversation to summarize yet."

    rows.reverse()
    topics: list[str] = []
    shared_titles: list[str] = []
    for row in rows:
        msg_text = str(row.get("content") or "").strip()
        if msg_text and not msg_text.startswith("/"):
            topics.append(msg_text[:90])
        for att in row.get("attachments") or []:
            if att.get("title"):
                shared_titles.append(str(att["title"]))

    lines = [f"Conversation Summary ({len(rows)} recent messages):"]
    if shared_titles:
        unique_titles = list(dict.fromkeys(shared_titles))[:5]
        lines.append(f"• Titles discussed/shared: {', '.join(unique_titles)}")
    if topics:
        highlights = topics[-3:]
        lines.append("• Key highlights:")
        for item in highlights:
            lines.append(f"  - {item}")
    else:
        lines.append("• Members mostly shared attachments and reactions.")
    return "\n".join(lines)


def _post_bot_message(
    conv_doc: dict[str, Any],
    *,
    actor_oid: ObjectId,
    content: str,
    bot_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    msg_doc = create_message_record(
        conversation_id=conv_doc["_id"],
        context_type=conv_doc.get("conversation_type", "group"),
        sender_id=actor_oid,
        content=content,
        is_bot=True,
        bot_metadata=bot_metadata,
    )
    serialized = serialize_message(msg_doc, sender_summary=dict(CINEBOT_SENDER_SUMMARY))
    publish_chat_event(
        conv_doc["_id"],
        "message.created",
        {"message": serialized},
        actor_id=actor_oid,
    )
    return serialized


def run_cinebot_command(
    conv_doc: dict[str, Any],
    *,
    actor_oid: ObjectId,
    command: str,
    arg: str = "",
) -> dict[str, Any]:
    """Execute a CineBot command within an authorized group or community channel."""
    if not is_cinebot_enabled_for_conversation(conv_doc):
        raise AuthorizationError(message="CineBot is disabled in this conversation.")

    clean_arg = sanitize_plain_text(str(arg or ""), collapse_whitespace=True)[:300]
    db = mongo.get_db()

    if command == "quiz":
        existing_state = conv_doc.get("cinebot_quiz_state") or {}
        next_idx = (int(existing_state.get("question_index", -1)) + 1) % len(_QUIZ_BANK)
        q = _QUIZ_BANK[next_idx]
        scores = dict(existing_state.get("scores") or {})
        quiz_state = {
            "active": True,
            "question_index": next_idx,
            "question": q["question"],
            "options": q["options"],
            "correct_index": q["correct_index"],
            "explanation": q["explanation"],
            "scores": scores,
            "updated_at": utc_now(),
        }
        db[CONVERSATIONS_COLLECTION].update_one(
            {"_id": conv_doc["_id"]},
            {"$set": {"cinebot_quiz_state": quiz_state}},
        )
        opts_lines = "\n".join(f"{i + 1}. {opt}" for i, opt in enumerate(q["options"]))
        text = f"CineBot Trivia:\n{q['question']}\n{opts_lines}\nTap an option below to answer!"
        return _post_bot_message(
            conv_doc,
            actor_oid=actor_oid,
            content=text,
            bot_metadata={
                "kind": "quiz",
                "question": q["question"],
                "options": q["options"],
                "scores": scores,
            },
        )

    if command == "recommend":
        recs = _pick_recommendations(clean_arg)
        lines = ["CineBot Recommendations:"]
        for r in recs:
            lines.append(f"• {r['title']} ({r['year']}, {r['media_type'].upper()}) — {r['reason']}")
        return _post_bot_message(
            conv_doc,
            actor_oid=actor_oid,
            content="\n".join(lines),
            bot_metadata={"kind": "recommend", "recommendations": recs},
        )

    if command == "poll":
        topic = clean_arg or "What should we watch next?"
        suggestion = {
            "question": topic if topic.endswith("?") else f"{topic}?",
            "options": ["Sci-Fi / Action", "Thriller / Mystery", "Comedy / Feel-Good"],
            "requires_confirmation": True,
        }
        text = (
            f"CineBot Poll Suggestion:\nQuestion: {suggestion['question']}\n"
            f"Options: {', '.join(suggestion['options'])}\n"
            "Click 'Publish Poll' to confirm and post this poll."
        )
        return _post_bot_message(
            conv_doc,
            actor_oid=actor_oid,
            content=text,
            bot_metadata={"kind": "poll_suggestion", "poll_suggestion": suggestion},
        )

    if command == "summary":
        summary_text = _build_conversation_summary(conv_doc["_id"])
        return _post_bot_message(
            conv_doc,
            actor_oid=actor_oid,
            content=summary_text,
            bot_metadata={"kind": "summary"},
        )

    if command == "watchparty":
        title_hint = clean_arg or "Interstellar"
        suggestion = {
            "question": f"Watch Party: When should we stream {title_hint}?",
            "options": ["Tonight 8:00 PM", "Friday 9:00 PM", "Saturday 8:30 PM"],
            "requires_confirmation": True,
        }
        text = (
            f"CineBot Watch Party Plan for {title_hint}:\n"
            "• Suggested picks: Interstellar, Dune: Part Two, or Arrival\n"
            "• Sync up in this chat and confirm the schedule poll below!"
        )
        return _post_bot_message(
            conv_doc,
            actor_oid=actor_oid,
            content=text,
            bot_metadata={"kind": "watchparty", "poll_suggestion": suggestion},
        )

    # Default @CineBot discussion assistant
    lower_arg = clean_arg.lower()
    has_spoiler = any(kw in lower_arg for kw in _SPOILER_KEYWORDS)
    prefix = "⚠️ Spoiler Warning: Proceed carefully if you haven't finished the title!\n" if has_spoiler else ""
    if not clean_arg:
        reply = (
            "CineBot here! Try `/quiz` for movie trivia, `/recommend sci-fi` for picks, "
            "`/poll` for poll ideas, `/summary` for a recap, or `/watchparty <title>`."
        )
    else:
        reply = (
            f"{prefix}CineBot Discussion Note on \"{clean_arg}\": "
            "Great topic for the room! Consider comparing character arcs, directorial motifs, "
            "and pacing—or run `/poll` to let everyone vote on their take."
        )
    meta: dict[str, Any] = {"kind": "chat"}
    if has_spoiler:
        meta["moderation_flag"] = "potential_spoiler"
    return _post_bot_message(conv_doc, actor_oid=actor_oid, content=reply, bot_metadata=meta)


def answer_cinebot_quiz(
    conversation_id: ObjectId | str,
    user_id: ObjectId | str,
    *,
    option_index: int,
) -> dict[str, Any]:
    """Score a member's answer to the active CineBot trivia quiz in a conversation."""
    uid = user_id if isinstance(user_id, ObjectId) else ObjectId(str(user_id))
    conv_doc, _ = require_conversation_member(conversation_id, uid)
    if not is_cinebot_enabled_for_conversation(conv_doc):
        raise AuthorizationError(message="CineBot is disabled in this conversation.")

    quiz = conv_doc.get("cinebot_quiz_state") or {}
    if not quiz.get("active"):
        raise ValidationError(message="No active trivia quiz in this conversation. Run /quiz first.")

    options = quiz.get("options") or []
    if not isinstance(option_index, int) or option_index < 0 or option_index >= len(options):
        raise ValidationError(message="Invalid quiz option selected.")

    is_correct = option_index == int(quiz.get("correct_index", -1))
    scores = dict(quiz.get("scores") or {})
    uid_str = str(uid)
    if is_correct:
        scores[uid_str] = int(scores.get(uid_str, 0)) + 1

    db = mongo.get_db()
    db[CONVERSATIONS_COLLECTION].update_one(
        {"_id": conv_doc["_id"]},
        {"$set": {"cinebot_quiz_state.scores": scores, "cinebot_quiz_state.updated_at": utc_now()}},
    )
    chosen = options[option_index]
    result_text = (
        f"Correct! '{chosen}' is right. {quiz.get('explanation', '')} (Your score: {scores.get(uid_str, 0)})"
        if is_correct
        else f"Not quite — '{chosen}' isn't the answer. Try another option or run /quiz for the next round!"
    )
    bot_msg = _post_bot_message(
        conv_doc,
        actor_oid=uid,
        content=result_text,
        bot_metadata={"kind": "quiz_result", "correct": is_correct, "scores": scores},
    )
    return {"correct": is_correct, "scores": scores, "message": bot_msg}


def maybe_handle_message(
    conv_doc: dict[str, Any],
    *,
    actor_oid: ObjectId,
    content: str,
) -> dict[str, Any] | None:
    """Trigger CineBot only when explicitly invoked and enabled for this conversation."""
    if not is_cinebot_enabled_for_conversation(conv_doc):
        return None
    detected = detect_cinebot_command(content)
    if not detected:
        return None
    cmd, arg = detected
    return run_cinebot_command(conv_doc, actor_oid=actor_oid, command=cmd, arg=arg)
