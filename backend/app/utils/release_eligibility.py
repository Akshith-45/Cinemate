"""Strict release-eligibility checks for CineMate recommendation feeds."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

UNRELEASED_STATUSES: frozenset[str] = frozenset(
    {
        "planned",
        "in production",
        "post production",
        "rumored",
        "canceled",
        "cancelled",
    }
)


def parse_release_date(raw_value: Any) -> date | None:
    """Parse a YYYY-MM-DD release/first-air date string conservatively."""
    if not isinstance(raw_value, str):
        return None
    cleaned = raw_value.strip()
    if len(cleaned) < 10:
        return None
    try:
        return datetime.strptime(cleaned[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def is_title_released(
    item: dict[str, Any] | None,
    *,
    reference_date: date | None = None,
) -> bool:
    """Return True only when a title's official release date is known and <= reference_date."""
    if not isinstance(item, dict):
        return False

    status = str(item.get("status") or "").strip().lower()
    if status in UNRELEASED_STATUSES:
        return False

    raw_date = item.get("release_date") or item.get("first_air_date")
    release_day = parse_release_date(raw_date)
    if release_day is None:
        return False

    today = reference_date if reference_date is not None else datetime.now(timezone.utc).date()
    return release_day <= today


def filter_released_items(
    items: list[dict[str, Any]] | None,
    *,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    """Filter a sequence of movie/TV dicts to only officially released items."""
    if not items:
        return []
    today = reference_date if reference_date is not None else datetime.now(timezone.utc).date()
    return [item for item in items if is_title_released(item, reference_date=today)]


def is_upcoming_release(
    item: dict[str, Any] | None,
    *,
    reference_date: date | None = None,
) -> bool:
    """Return True only when a movie's official release date is strictly in the future."""
    if not isinstance(item, dict):
        return False
    if str(item.get("media_type") or "movie").strip().lower() == "tv":
        return False

    release_day = parse_release_date(item.get("release_date"))
    if release_day is None:
        return False

    today = reference_date if reference_date is not None else datetime.now(timezone.utc).date()
    return release_day > today


def filter_upcoming_items(
    items: list[dict[str, Any]] | None,
    *,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    """Filter a sequence of movie dicts to only genuinely upcoming releases."""
    if not items:
        return []
    today = reference_date if reference_date is not None else datetime.now(timezone.utc).date()
    return [item for item in items if is_upcoming_release(item, reference_date=today)]
