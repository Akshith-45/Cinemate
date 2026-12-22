"""Render-compatible realtime messaging & presence service (MongoDB-backed SSE)."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Iterator

from bson import ObjectId

from app.extensions import mongo
from app.models import CHAT_EVENTS_COLLECTION, ensure_message_indexes, insert_realtime_event

_SUB_CONDITION = threading.Condition()
_PRESENCE_LOCK = threading.Lock()
_PRESENCE_TTL_SECONDS = 90.0
_ONLINE_USERS: dict[str, float] = {}


def update_presence(user_id: ObjectId | str, *, online: bool = True) -> None:
    """Record user online/offline heartbeat in lightweight in-process presence map."""
    uid = str(user_id)
    now = time.monotonic()
    with _PRESENCE_LOCK:
        if online:
            _ONLINE_USERS[uid] = now
        else:
            _ONLINE_USERS.pop(uid, None)


def is_user_online(user_id: ObjectId | str) -> bool:
    """Return True if user has sent a heartbeat within the presence TTL."""
    uid = str(user_id)
    now = time.monotonic()
    with _PRESENCE_LOCK:
        ts = _ONLINE_USERS.get(uid)
        if ts is None:
            return False
        if now - ts > _PRESENCE_TTL_SECONDS:
            _ONLINE_USERS.pop(uid, None)
            return False
        return True


def publish_chat_event(
    conversation_id: ObjectId,
    event_type: str,
    payload: dict[str, Any],
    *,
    actor_id: ObjectId | None = None,
) -> dict[str, Any]:
    """Persist a realtime chat event in MongoDB and wake local SSE subscribers."""
    event_doc = insert_realtime_event(
        conversation_id=conversation_id,
        event_type=event_type,
        payload=payload,
        actor_id=actor_id,
    )
    with _SUB_CONDITION:
        _SUB_CONDITION.notify_all()
    return event_doc


def _format_sse(event_id: str, event_type: str, data: dict[str, Any]) -> str:
    return f"id: {event_id}\nevent: {event_type}\ndata: {json.dumps(data)}\n\n"


def iter_authorized_events(
    user_id: ObjectId,
    authorized_conversation_ids: list[ObjectId],
    *,
    since_id: ObjectId | None = None,
    max_seconds: float = 20.0,
    once: bool = False,
) -> Iterator[str]:
    """Stream authorized SSE events from MongoDB with fast in-process wakeups."""
    update_presence(user_id, online=True)
    db = mongo.get_db()
    ensure_message_indexes(db)

    cursor_id = since_id
    deadline = time.monotonic() + max(0.5, min(max_seconds, 55.0))

    yield _format_sse(
        str(cursor_id or "0"),
        "connected",
        {"user_id": str(user_id), "conversation_count": len(authorized_conversation_ids)},
    )

    if not authorized_conversation_ids:
        return

    while True:
        query: dict[str, Any] = {"conversation_id": {"$in": authorized_conversation_ids}}
        if cursor_id is not None:
            query["_id"] = {"$gt": cursor_id}

        events = list(db[CHAT_EVENTS_COLLECTION].find(query).sort([("_id", 1)]).limit(50))
        for ev in events:
            cursor_id = ev["_id"]
            yield _format_sse(
                str(ev["_id"]),
                str(ev.get("event_type") or "message"),
                {
                    "id": str(ev["_id"]),
                    "conversation_id": str(ev["conversation_id"]),
                    "event_type": ev.get("event_type"),
                    "payload": ev.get("payload") or {},
                    "created_at": ev["created_at"].isoformat() if ev.get("created_at") else None,
                },
            )

        if once or time.monotonic() >= deadline:
            break

        with _SUB_CONDITION:
            _SUB_CONDITION.wait(timeout=1.5)
        update_presence(user_id, online=True)
