"""MongoDB model for encrypted runtime external API integration credentials."""

from __future__ import annotations

import logging
from typing import Any

from pymongo import ASCENDING, DESCENDING, IndexModel, ReturnDocument
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.user_model import utc_now
from app.utils.db_indexes import ensure_indexes_once
from app.utils.errors import DatabaseConnectionError

logger = logging.getLogger(__name__)

INTEGRATION_CONFIGS_COLLECTION = "integration_configs"


def _resolve_db(db: Database[Any] | None = None) -> Database[Any]:
    return db if db is not None else mongo.get_db()


def _create_integration_config_indexes(target_db: Database[Any]) -> None:
    try:
        target_db[INTEGRATION_CONFIGS_COLLECTION].create_indexes(
            [
                IndexModel([("provider", ASCENDING)], unique=True, name="uq_integration_provider"),
                IndexModel([("updated_at", DESCENDING)], name="idx_integration_updated_at"),
            ]
        )
    except PyMongoError as exc:
        logger.error(
            "Failed to ensure integration_configs indexes",
            extra={"collection": INTEGRATION_CONFIGS_COLLECTION, "error_type": type(exc).__name__},
        )
        raise DatabaseConnectionError(
            message="Unable to initialize integration configuration indexes.",
            details={"collection": INTEGRATION_CONFIGS_COLLECTION, "error_type": type(exc).__name__},
        ) from exc


def ensure_integration_config_indexes(db: Database[Any] | None = None) -> None:
    """Create unique provider and updated_at indexes idempotently."""
    target_db = _resolve_db(db)
    ensure_indexes_once(target_db, "integration_configs", _create_integration_config_indexes)


def get_integration_config(provider: str, db: Database[Any] | None = None) -> dict[str, Any] | None:
    """Fetch a single provider configuration document."""
    target_db = _resolve_db(db)
    ensure_integration_config_indexes(target_db)
    return target_db[INTEGRATION_CONFIGS_COLLECTION].find_one({"provider": provider})


def list_integration_configs(db: Database[Any] | None = None) -> list[dict[str, Any]]:
    """Fetch all stored provider configuration documents."""
    target_db = _resolve_db(db)
    ensure_integration_config_indexes(target_db)
    return list(target_db[INTEGRATION_CONFIGS_COLLECTION].find({}))


def upsert_integration_config(
    provider: str,
    *,
    encrypted_credential: dict[str, Any],
    previous_encrypted_credential: dict[str, Any] | None,
    credential_version: int,
    masked_key: str,
    previous_masked_key: str | None,
    validation_status: str,
    last_error: str | None,
    updated_by: str,
    db: Database[Any] | None = None,
) -> dict[str, Any]:
    """Insert or update an encrypted runtime provider credential."""
    target_db = _resolve_db(db)
    ensure_integration_config_indexes(target_db)
    now = utc_now()
    doc = target_db[INTEGRATION_CONFIGS_COLLECTION].find_one_and_update(
        {"provider": provider},
        {
            "$set": {
                "provider": provider,
                "encrypted_credential": encrypted_credential,
                "previous_encrypted_credential": previous_encrypted_credential,
                "credential_version": int(credential_version),
                "active": True,
                "masked_key": masked_key,
                "previous_masked_key": previous_masked_key,
                "validation_status": validation_status,
                "last_validated_at": now,
                "last_error": last_error,
                "updated_at": now,
                "updated_by": updated_by,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc


def update_integration_validation_state(
    provider: str,
    *,
    validation_status: str,
    last_error: str | None,
    db: Database[Any] | None = None,
) -> dict[str, Any] | None:
    """Update validation timestamp/status on an existing runtime override without altering credentials."""
    target_db = _resolve_db(db)
    ensure_integration_config_indexes(target_db)
    now = utc_now()
    return target_db[INTEGRATION_CONFIGS_COLLECTION].find_one_and_update(
        {"provider": provider},
        {
            "$set": {
                "validation_status": validation_status,
                "last_validated_at": now,
                "last_error": last_error,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
