"""Thread-safe per-database index initialization guard."""

from __future__ import annotations

import threading
from typing import Any, Callable

from pymongo.database import Database

_INDEX_LOCK = threading.Lock()
_ENSURED_INDEX_KEYS: set[tuple[int, str, str]] = set()


def ensure_indexes_once(
    db: Database[Any],
    index_group: str,
    create_fn: Callable[[Database[Any]], None],
) -> None:
    """Run ``create_fn(db)`` at most once per Database instance and index group."""
    db_name = str(getattr(db, "name", "") or "")
    key = (id(db), db_name, index_group)
    with _INDEX_LOCK:
        if key in _ENSURED_INDEX_KEYS:
            return
    create_fn(db)
    with _INDEX_LOCK:
        _ENSURED_INDEX_KEYS.add(key)


def clear_index_cache() -> None:
    """Clear memoized index keys (called on Mongo client reset/close)."""
    with _INDEX_LOCK:
        _ENSURED_INDEX_KEYS.clear()
