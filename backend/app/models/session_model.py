"""MongoDB session, OAuth transaction, and system settings index definitions."""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, IndexModel
from pymongo.database import Database

from app.utils.db_indexes import ensure_indexes_once

SESSION_COLLECTION = "sessions"
OAUTH_TX_COLLECTION = "oauth_transactions"
SYSTEM_SETTINGS_COLLECTION = "system_settings"


def _create_auth_indexes(db: Database[Any]) -> None:
    db[SESSION_COLLECTION].create_indexes(
        [
            IndexModel([("token_hash", ASCENDING)], unique=True, name="uq_sessions_token_hash"),
            IndexModel([("user_id", ASCENDING)], name="idx_sessions_user_id"),
            IndexModel(
                [("expires_at", ASCENDING)],
                expireAfterSeconds=0,
                name="ttl_sessions_expires_at",
            ),
        ]
    )

    db[OAUTH_TX_COLLECTION].create_indexes(
        [
            IndexModel([("state_hash", ASCENDING)], unique=True, name="uq_oauth_tx_state_hash"),
            IndexModel(
                [("expires_at", ASCENDING)],
                expireAfterSeconds=0,
                name="ttl_oauth_tx_expires_at",
            ),
        ]
    )


def ensure_auth_indexes(db: Database[Any]) -> None:
    """Create indexes for server-side sessions and OAuth state/nonce challenges."""
    ensure_indexes_once(db, "auth_sessions_and_oauth", _create_auth_indexes)
