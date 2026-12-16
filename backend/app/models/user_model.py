"""MongoDB user schema, index definitions, and serialisation helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.database import Database

USER_COLLECTION = "users"

VALID_ROLES: frozenset[str] = frozenset({"user", "admin"})
VALID_ACCOUNT_STATUSES: frozenset[str] = frozenset({"active", "suspended", "deactivated"})

DEFAULT_PRIVACY_SETTINGS: dict[str, Any] = {
    "profile_visibility": "public",
    "show_watchlist": True,
    "show_reviews": True,
    "show_gist": True,
    "allow_recommendations": True,
}


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_user_indexes(db: Database[Any]) -> None:
    """Create unique and query indexes on the users collection."""
    db[USER_COLLECTION].create_indexes(
        [
            IndexModel([("google_id", ASCENDING)], unique=True, name="uq_users_google_id"),
            IndexModel([("email", ASCENDING)], unique=True, name="uq_users_email"),
            IndexModel(
                [("username_lower", ASCENDING)],
                unique=True,
                sparse=True,
                name="uq_users_username_lower",
            ),
            IndexModel([("account_status", ASCENDING)], name="idx_users_account_status"),
        ]
    )


def build_new_user_document(
    *,
    google_id: str,
    email: str,
    email_verified: bool,
    display_name: str,
    profile_picture_url: str = "",
) -> dict[str, Any]:
    """Construct a validated initial MongoDB user document for Google registration."""
    now = utc_now()
    return {
        "google_id": google_id,
        "email": email.strip().lower(),
        "email_verified": bool(email_verified),
        "display_name": display_name,
        "profile_picture_url": profile_picture_url,
        "profile_picture_public_id": None,
        "profile_picture_source": "google" if profile_picture_url else "none",
        "bio": "",
        "created_at": now,
        "updated_at": now,
        "account_status": "active",
        "role": "user",
        "privacy_settings": dict(DEFAULT_PRIVACY_SETTINGS),
        "preferred_language": "en",
        "preferred_country": "US",
        "onboarding_completed": False,
    }


def _isoformat(value: Any) -> str | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value) if value is not None else None


def serialize_user(
    doc: dict[str, Any],
    *,
    include_private: bool = True,
    viewer_follows: bool = False,
) -> dict[str, Any]:
    """Convert a MongoDB user document into a safe JSON-serialisable dictionary."""
    privacy = {
        **DEFAULT_PRIVACY_SETTINGS,
        **(doc.get("privacy_settings") or {}),
    }

    public_payload: dict[str, Any] = {
        "id": str(doc["_id"]),
        "username": doc.get("username"),
        "display_name": doc.get("display_name", ""),
        "profile_picture_url": doc.get("profile_picture_url", ""),
        "bio": doc.get("bio", ""),
        "created_at": _isoformat(doc.get("created_at")),
        "onboarding_completed": bool(doc.get("onboarding_completed", False)),
    }

    if not include_private:
        visibility = privacy.get("profile_visibility", "public")
        if visibility == "private" or (visibility == "followers" and not viewer_follows):
            return {
                "id": str(doc["_id"]),
                "username": doc.get("username"),
                "display_name": doc.get("display_name", ""),
                "profile_visibility": visibility,
            }
        public_payload["privacy_settings"] = {
            "profile_visibility": visibility,
            "show_watchlist": bool(privacy.get("show_watchlist", True)),
            "show_reviews": bool(privacy.get("show_reviews", True)),
            "show_gist": bool(privacy.get("show_gist", True)),
        }
        return public_payload

    return {
        **public_payload,
        "email": doc.get("email", ""),
        "email_verified": bool(doc.get("email_verified", False)),
        "updated_at": _isoformat(doc.get("updated_at")),
        "account_status": doc.get("account_status", "active"),
        "role": doc.get("role", "user"),
        "privacy_settings": privacy,
        "preferred_language": doc.get("preferred_language", "en"),
        "preferred_country": doc.get("preferred_country", "US"),
    }
