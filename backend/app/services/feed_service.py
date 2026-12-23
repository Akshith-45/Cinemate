"""Personalised social activity feed service aggregating followed users' public activities."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    DEFAULT_PRIVACY_SETTINGS,
    REVIEW_COMMENTS_COLLECTION,
    REVIEW_LIKES_COLLECTION,
    REVIEWS_COLLECTION,
    USER_COLLECTION,
    USER_FOLLOWS_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    get_verdicts_by_ids,
    list_following_user_ids,
)
from app.services.review_service import build_safe_author_summary, is_review_visible_to_viewer
from app.utils.errors import AppError
from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page

logger = logging.getLogger(__name__)


def _coerce_oid(value: Any, field_name: str) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    return validate_object_id(value, field_name)


def _validate_int_limit(value: Any, *, max_val: int) -> int:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            value = int(stripped)
    return int(validate_number_range(value, field_name="limit", min_val=1, max_val=max_val, integer_only=True))


def _iso(dt: Any) -> str:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(dt or "")


def _sort_key_dt(dt: Any) -> float:
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return 0.0


def get_social_feed(
    viewer_id: Any,
    *,
    page: Any = 1,
    limit: Any = 20,
) -> dict[str, Any]:
    """Return paginated chronological activities from followed users, enforcing privacy."""
    v_oid = _coerce_oid(viewer_id, "viewer_id")
    clean_page = validate_pagination_page(page, max_page=1000)
    clean_limit = _validate_int_limit(limit, max_val=40)

    try:
        db = mongo.get_db()
        from app.models.block_model import list_blocked_user_ids

        blocked_ids = list_blocked_user_ids(v_oid)
        following_oids = [
            oid for oid in list_following_user_ids(v_oid) if oid != v_oid and oid not in blocked_ids
        ]
        if not following_oids:
            return {
                "items": [],
                "page": clean_page,
                "limit": clean_limit,
                "total": 0,
                "total_pages": 0,
                "has_next": False,
            }

        followed_users = {
            str(u["_id"]): u
            for u in db[USER_COLLECTION].find(
                {
                    "_id": {"$in": following_oids},
                    "account_status": "active",
                    "privacy_settings.profile_visibility": {"$ne": "private"},
                }
            )
        }
        visible_oids = [ObjectId(uid) for uid in followed_users.keys()]
        if not visible_oids:
            return {
                "items": [],
                "page": clean_page,
                "limit": clean_limit,
                "total": 0,
                "total_pages": 0,
                "has_next": False,
            }

        fetch_cap = min(200, clean_page * clean_limit * 2)
        raw_entries: list[dict[str, Any]] = []

        # 1. Watched & Rewatched events
        events = list(
            db[ACTIVITY_EVENTS_COLLECTION]
            .find({"user_id": {"$in": visible_oids}, "event_type": {"$in": ["watched", "rewatched"]}})
            .sort([("occurred_at", DESCENDING)])
            .limit(fetch_cap)
        )
        state_keys = list({(e["user_id"], int(e["tmdb_id"]), e["media_type"]) for e in events})
        snapshot_map: dict[tuple[str, int, str], dict[str, Any]] = {}
        if state_keys:
            or_clauses = [
                {"user_id": uid, "tmdb_id": tid, "media_type": mtype}
                for uid, tid, mtype in state_keys
            ]
            for st in db[USER_MOVIE_STATES_COLLECTION].find({"$or": or_clauses}):
                snapshot_map[(str(st["user_id"]), int(st["tmdb_id"]), st["media_type"])] = (
                    st.get("movie_snapshot") or {}
                )

        for ev in events:
            uid_str = str(ev["user_id"])
            tid = int(ev["tmdb_id"])
            mtype = ev["media_type"]
            snap = snapshot_map.get((uid_str, tid, mtype)) or {}
            raw_entries.append(
                {
                    "id": f"ev:{ev['_id']}",
                    "dedup_key": f"{ev['event_type']}:{uid_str}:{mtype}:{tid}",
                    "activity_type": ev["event_type"],
                    "actor": build_safe_author_summary(followed_users.get(uid_str)),
                    "media": {
                        "tmdb_id": tid,
                        "media_type": mtype,
                        "title": snap.get("title") or f"TMDB #{tid}",
                        "poster_path": snap.get("poster_path"),
                        "release_year": snap.get("release_year"),
                    },
                    "created_at": _iso(ev.get("occurred_at")),
                    "_ts": _sort_key_dt(ev.get("occurred_at")),
                }
            )

        # 2. Published reviews & verdicts (respecting show_reviews)
        review_author_oids = [
            ObjectId(uid)
            for uid, udoc in followed_users.items()
            if bool({**DEFAULT_PRIVACY_SETTINGS, **(udoc.get("privacy_settings") or {})}.get("show_reviews", True))
        ]
        reviews = (
            list(
                db[REVIEWS_COLLECTION]
                .find({"user_id": {"$in": review_author_oids}, "status": "active"})
                .sort([("created_at", DESCENDING)])
                .limit(fetch_cap)
            )
            if review_author_oids
            else []
        )
        verdict_ids = [r["verdict_id"] for r in reviews if r.get("verdict_id")]
        verdicts_map = get_verdicts_by_ids(verdict_ids) if verdict_ids else {}

        for rev in reviews:
            uid_str = str(rev["user_id"])
            snap = rev.get("movie_snapshot") or {}
            vid = rev.get("verdict_id")
            verdict = verdicts_map.get(vid) if vid else None
            raw_entries.append(
                {
                    "id": f"rev:{rev['_id']}",
                    "dedup_key": f"review:{rev['_id']}",
                    "activity_type": "review_published",
                    "actor": build_safe_author_summary(followed_users.get(uid_str)),
                    "media": {
                        "tmdb_id": int(rev["tmdb_id"]),
                        "media_type": rev["media_type"],
                        "title": snap.get("title") or f"TMDB #{rev['tmdb_id']}",
                        "poster_path": snap.get("poster_path"),
                        "release_year": snap.get("release_year"),
                    },
                    "review": {
                        "id": str(rev["_id"]),
                        "title": rev.get("title", ""),
                        "body_preview": (rev.get("body") or "")[:180],
                        "contains_spoilers": bool(rev.get("contains_spoilers", False)),
                        "likes_count": int(rev.get("likes_count", 0)),
                        "verdict": verdict,
                    },
                    "created_at": _iso(rev.get("created_at")),
                    "_ts": _sort_key_dt(rev.get("created_at")),
                }
            )

        # 3. Comments & Likes on reviews
        comments = list(
            db[REVIEW_COMMENTS_COLLECTION]
            .find({"user_id": {"$in": visible_oids}, "status": "active"})
            .sort([("created_at", DESCENDING)])
            .limit(fetch_cap)
        )
        likes = list(
            db[REVIEW_LIKES_COLLECTION]
            .find({"user_id": {"$in": visible_oids}})
            .sort([("created_at", DESCENDING)])
            .limit(fetch_cap)
        )
        ref_review_oids = list({c["review_id"] for c in comments} | {lk["review_id"] for lk in likes})
        ref_reviews_map = (
            {
                str(r["_id"]): r
                for r in db[REVIEWS_COLLECTION].find({"_id": {"$in": ref_review_oids}, "status": "active"})
            }
            if ref_review_oids
            else {}
        )
        ref_author_oids = list({r["user_id"] for r in ref_reviews_map.values()})
        ref_authors_map = (
            {str(u["_id"]): u for u in db[USER_COLLECTION].find({"_id": {"$in": ref_author_oids}})}
            if ref_author_oids
            else {}
        )

        for com in comments:
            rev = ref_reviews_map.get(str(com["review_id"]))
            if not rev:
                continue
            rev_author = ref_authors_map.get(str(rev["user_id"]))
            if not is_review_visible_to_viewer(rev_author, str(rev["user_id"]), str(v_oid)):
                continue
            uid_str = str(com["user_id"])
            snap = rev.get("movie_snapshot") or {}
            raw_entries.append(
                {
                    "id": f"com:{com['_id']}",
                    "dedup_key": f"comment:{com['_id']}",
                    "activity_type": "review_commented",
                    "actor": build_safe_author_summary(followed_users.get(uid_str)),
                    "media": {
                        "tmdb_id": int(rev["tmdb_id"]),
                        "media_type": rev["media_type"],
                        "title": snap.get("title") or f"TMDB #{rev['tmdb_id']}",
                        "poster_path": snap.get("poster_path"),
                        "release_year": snap.get("release_year"),
                    },
                    "review": {
                        "id": str(rev["_id"]),
                        "title": rev.get("title", ""),
                        "author": build_safe_author_summary(rev_author),
                    },
                    "comment_preview": (com.get("body") or "")[:160],
                    "created_at": _iso(com.get("created_at")),
                    "_ts": _sort_key_dt(com.get("created_at")),
                }
            )

        for lk in likes:
            rev = ref_reviews_map.get(str(lk["review_id"]))
            if not rev:
                continue
            rev_author = ref_authors_map.get(str(rev["user_id"]))
            if not is_review_visible_to_viewer(rev_author, str(rev["user_id"]), str(v_oid)):
                continue
            uid_str = str(lk["user_id"])
            snap = rev.get("movie_snapshot") or {}
            raw_entries.append(
                {
                    "id": f"rlike:{lk['_id']}",
                    "dedup_key": f"review_like:{uid_str}:{rev['_id']}",
                    "activity_type": "review_liked",
                    "actor": build_safe_author_summary(followed_users.get(uid_str)),
                    "media": {
                        "tmdb_id": int(rev["tmdb_id"]),
                        "media_type": rev["media_type"],
                        "title": snap.get("title") or f"TMDB #{rev['tmdb_id']}",
                        "poster_path": snap.get("poster_path"),
                        "release_year": snap.get("release_year"),
                    },
                    "review": {
                        "id": str(rev["_id"]),
                        "title": rev.get("title", ""),
                        "author": build_safe_author_summary(rev_author),
                    },
                    "created_at": _iso(lk.get("created_at")),
                    "_ts": _sort_key_dt(lk.get("created_at")),
                }
            )

        # 4. Follow events by followed users
        follow_edges = list(
            db[USER_FOLLOWS_COLLECTION]
            .find({"follower_id": {"$in": visible_oids}, "following_id": {"$ne": v_oid}})
            .sort([("created_at", DESCENDING)])
            .limit(fetch_cap)
        )
        target_oids = list({e["following_id"] for e in follow_edges})
        targets_map = (
            {
                str(u["_id"]): u
                for u in db[USER_COLLECTION].find(
                    {
                        "_id": {"$in": target_oids},
                        "account_status": "active",
                        "privacy_settings.profile_visibility": {"$ne": "private"},
                    }
                )
            }
            if target_oids
            else {}
        )
        for edge in follow_edges:
            target_doc = targets_map.get(str(edge["following_id"]))
            if not target_doc:
                continue
            uid_str = str(edge["follower_id"])
            raw_entries.append(
                {
                    "id": f"fol:{edge['_id']}",
                    "dedup_key": f"follow:{uid_str}:{edge['following_id']}",
                    "activity_type": "user_followed",
                    "actor": build_safe_author_summary(followed_users.get(uid_str)),
                    "target_user": build_safe_author_summary(target_doc),
                    "created_at": _iso(edge.get("created_at")),
                    "_ts": _sort_key_dt(edge.get("created_at")),
                }
            )

        # Sort chronologically descending and deduplicate
        raw_entries.sort(key=lambda it: it["_ts"], reverse=True)
        seen_keys: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for entry in raw_entries:
            dkey = entry.pop("dedup_key", entry["id"])
            entry.pop("_ts", None)
            if dkey in seen_keys:
                continue
            seen_keys.add(dkey)
            deduped.append(entry)

        total = len(deduped)
        start = (clean_page - 1) * clean_limit
        paged = deduped[start : start + clean_limit]
        total_pages = max(1, (total + clean_limit - 1) // clean_limit) if total else 0
        return {
            "items": paged,
            "page": clean_page,
            "limit": clean_limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": start + clean_limit < total,
        }
    except PyMongoError as exc:
        logger.warning("Failed to build social feed", extra={"error_type": type(exc).__name__})
        raise AppError(
            message="Unable to load activity feed.",
            status_code=503,
            code="DATABASE_UNAVAILABLE",
        ) from exc
