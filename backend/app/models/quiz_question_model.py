"""MongoDB quiz_questions collection model, indexes, and validation helpers (Phase 5.3)."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.errors import AppError, NotFoundError, ValidationError

logger = logging.getLogger(__name__)

QUIZ_QUESTIONS_COLLECTION = "quiz_questions"

VALID_QUIZ_DIFFICULTIES: frozenset[str] = frozenset({"medium", "hard", "expert"})
VALID_QUESTION_STATUSES: frozenset[str] = frozenset({"pending", "approved", "rejected"})
_STOPWORDS: frozenset[str] = frozenset(
    {"the", "a", "an", "in", "of", "to", "is", "are", "was", "were", "which", "what", "who", "how", "and", "or", "for"}
)
VALID_QUIZ_CATEGORIES: frozenset[str] = frozenset(
    {
        "plot_details",
        "character_relationships",
        "character_motivations",
        "story_consequences",
        "objects_and_locations",
        "story_connections",
        "filmmaking_decisions",
        "narrative_structure",
        "dialogue_context",
        "attentive_details",
    }
)


def ensure_quiz_question_indexes(db: Database[Any]) -> None:
    """Create indexes on quiz_questions idempotently."""
    db[QUIZ_QUESTIONS_COLLECTION].create_indexes(
        [
            IndexModel([("question_id", ASCENDING)], unique=True, name="uq_quiz_question_id"),
            IndexModel(
                [("tmdb_id", ASCENDING), ("media_type", ASCENDING), ("status", ASCENDING), ("difficulty", ASCENDING)],
                name="idx_quiz_questions_media_status_diff",
            ),
            IndexModel(
                [("related_tmdb_ids", ASCENDING), ("status", ASCENDING)],
                name="idx_quiz_questions_related_status",
            ),
            IndexModel([("created_at", DESCENDING)], name="idx_quiz_questions_created"),
            IndexModel([("status", ASCENDING), ("created_at", DESCENDING)], name="idx_quiz_questions_status_created"),
        ]
    )


def _normalize_question_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _content_tokens(text: str) -> set[str]:
    return {tok for tok in _normalize_question_text(text).split() if len(tok) > 2 and tok not in _STOPWORDS}


def is_near_duplicate_question(
    existing_texts: list[str],
    candidate_text: str,
    *,
    threshold: float = 0.78,
) -> bool:
    """Return True when candidate_text is identical or near-duplicate to any existing question."""
    norm_cand = _normalize_question_text(candidate_text)
    if not norm_cand:
        return True
    cand_tokens = _content_tokens(candidate_text)
    for existing in existing_texts:
        if _normalize_question_text(existing) == norm_cand:
            return True
        ex_tokens = _content_tokens(existing)
        if cand_tokens and ex_tokens:
            union_size = len(cand_tokens | ex_tokens)
            if union_size > 0 and (len(cand_tokens & ex_tokens) / union_size) >= threshold:
                return True
    return False


def compute_question_id(tmdb_id: int, media_type: str, question_text: str) -> str:
    """Deterministic question ID to prevent duplicate questions in the bank."""
    raw = f"{media_type}:{int(tmdb_id)}:{_normalize_question_text(question_text)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def validate_question_payload(raw: Any) -> dict[str, Any] | None:
    """Validate and normalize a generated quiz question; return None if invalid."""
    if not isinstance(raw, dict):
        return None
    q_text = str(raw.get("question_text") or "").strip()
    if len(q_text) < 15 or len(q_text) > 400:
        return None

    options_raw = raw.get("options")
    if not isinstance(options_raw, list) or len(options_raw) != 4:
        return None
    options = [str(opt or "").strip() for opt in options_raw]
    if any(not opt or len(opt) > 220 for opt in options):
        return None
    if len({opt.lower() for opt in options}) != 4:
        return None

    correct_idx = raw.get("correct_index")
    if not isinstance(correct_idx, int) or isinstance(correct_idx, bool) or correct_idx not in {0, 1, 2, 3}:
        return None

    explanation = str(raw.get("explanation") or "").strip()
    if len(explanation) < 10 or len(explanation) > 500:
        return None

    difficulty = str(raw.get("difficulty") or "medium").strip().lower()
    if difficulty not in VALID_QUIZ_DIFFICULTIES:
        difficulty = "medium"

    category = str(raw.get("category") or "plot_details").strip().lower()
    if category not in VALID_QUIZ_CATEGORIES:
        category = "plot_details"

    raw_evidence = raw.get("evidence")
    if isinstance(raw_evidence, dict):
        evidence_text = str(raw_evidence.get("fact") or raw_evidence.get("quote") or "").strip()
    else:
        evidence_text = str(raw_evidence or "").strip()
    if len(evidence_text) > 500:
        evidence_text = evidence_text[:500].strip()

    return {
        "question_text": q_text,
        "options": options,
        "correct_index": correct_idx,
        "explanation": explanation,
        "difficulty": difficulty,
        "category": category,
        "evidence": evidence_text,
    }


def save_questions(
    *,
    tmdb_id: int,
    media_type: str,
    title: str,
    questions: list[dict[str, Any]],
    source: str,
    status: str = "pending",
    validation_status: str = "pending_review",
    evidence_source: str = "",
    related_tmdb_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Persist validated quiz questions idempotently with evidence and near-duplicate checks."""
    now = utc_now()
    saved: list[dict[str, Any]] = []
    rel_ids = sorted({int(x) for x in (related_tmdb_ids or [tmdb_id])})
    target_status = status if status in VALID_QUESTION_STATUSES else "pending"

    try:
        db = mongo.get_db()
        ensure_quiz_question_indexes(db)
        col = db[QUIZ_QUESTIONS_COLLECTION]
        existing_texts = [
            d.get("question_text", "")
            for d in col.find(
                {"tmdb_id": int(tmdb_id), "media_type": media_type, "status": {"$in": ["approved", "pending"]}},
                {"question_text": 1},
            )
        ]

        for raw in questions:
            cleaned = validate_question_payload(raw)
            if not cleaned:
                continue
            # Never auto-approve a question without supporting evidence
            eff_status = target_status
            eff_val_status = validation_status
            if eff_status == "approved" and not cleaned.get("evidence"):
                eff_status = "pending"
                eff_val_status = "missing_evidence"

            if is_near_duplicate_question(existing_texts, cleaned["question_text"]):
                continue

            qid = compute_question_id(tmdb_id, media_type, cleaned["question_text"])
            doc = {
                "question_id": qid,
                "tmdb_id": int(tmdb_id),
                "media_type": media_type,
                "movie_title": title,
                "related_tmdb_ids": rel_ids,
                **cleaned,
                "evidence_source": evidence_source or source,
                "validation_status": eff_val_status,
                "source": source,
                "status": eff_status,
                "reviewed_by": None,
                "reviewed_at": None,
                "rejection_reason": None,
                "created_at": now,
            }
            try:
                col.update_one(
                    {"question_id": qid},
                    {"$setOnInsert": doc},
                    upsert=True,
                )
            except DuplicateKeyError:
                pass
            stored = col.find_one({"question_id": qid})
            if stored:
                saved.append(stored)
                existing_texts.append(cleaned["question_text"])
        return saved
    except PyMongoError as exc:
        logger.warning("Failed to persist quiz questions", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to save quiz questions.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc


def save_approved_questions(
    *,
    tmdb_id: int,
    media_type: str,
    title: str,
    questions: list[dict[str, Any]],
    source: str,
    related_tmdb_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Backwards-compatible wrapper that requires evidence for approved persistence."""
    return save_questions(
        tmdb_id=tmdb_id,
        media_type=media_type,
        title=title,
        questions=questions,
        source=source,
        status="approved",
        validation_status="verified",
        related_tmdb_ids=related_tmdb_ids,
    )


def find_pending_questions(*, limit: int = 50) -> list[dict[str, Any]]:
    """List pending quiz questions awaiting reviewer approval."""
    db = mongo.get_db()
    ensure_quiz_question_indexes(db)
    return list(
        db[QUIZ_QUESTIONS_COLLECTION]
        .find({"status": "pending"})
        .sort("created_at", DESCENDING)
        .limit(max(1, min(int(limit), 100)))
    )


def review_question(
    question_id: str,
    *,
    reviewer_id: Any,
    action: str,
    reason: str = "",
) -> dict[str, Any]:
    """Approve or reject a quiz question as an authorised reviewer."""
    act = str(action or "").strip().lower()
    if act not in {"approve", "reject"}:
        raise ValidationError(message="Validation failed", errors={"action": "action must be 'approve' or 'reject'."})

    db = mongo.get_db()
    ensure_quiz_question_indexes(db)
    existing = db[QUIZ_QUESTIONS_COLLECTION].find_one({"question_id": str(question_id).strip()})
    if not existing:
        raise NotFoundError(message="Quiz question not found.", code="QUIZ_QUESTION_NOT_FOUND")
    if act == "approve" and not str(existing.get("evidence") or "").strip():
        raise ValidationError(
            message="Cannot approve a question without supporting evidence.",
            errors={"evidence": "Supporting evidence is required before approval."},
        )

    now = utc_now()
    new_status = "approved" if act == "approve" else "rejected"
    val_status = "reviewer_approved" if act == "approve" else "reviewer_rejected"
    reviewer_oid = reviewer_id if isinstance(reviewer_id, ObjectId) else str(reviewer_id)
    updated = db[QUIZ_QUESTIONS_COLLECTION].find_one_and_update(
        {"question_id": existing["question_id"]},
        {
            "$set": {
                "status": new_status,
                "validation_status": val_status,
                "reviewed_by": str(reviewer_oid),
                "reviewed_at": now,
                "rejection_reason": str(reason or "").strip()[:300] if act == "reject" else None,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return updated or existing


def find_approved_questions_for_movies(
    tmdb_ids: list[int],
    *,
    media_type: str = "movie",
    difficulty: str = "mixed",
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Fetch approved questions matching any of tmdb_ids."""
    if not tmdb_ids:
        return []
    try:
        db = mongo.get_db()
        ensure_quiz_question_indexes(db)
        query: dict[str, Any] = {
            "tmdb_id": {"$in": [int(tid) for tid in tmdb_ids]},
            "media_type": media_type,
            "status": "approved",
        }
        if difficulty in VALID_QUIZ_DIFFICULTIES:
            query["difficulty"] = difficulty
        return list(db[QUIZ_QUESTIONS_COLLECTION].find(query).limit(limit))
    except PyMongoError as exc:
        logger.warning("Failed to query quiz questions", extra={"error_type": type(exc).__name__})
        return []
