"""Encrypted runtime integration credential management, validation, caching, and rollback."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import requests
from flask import current_app, has_app_context
from pymongo.errors import PyMongoError

from app.extensions import mongo
from app.models.admin_audit_model import record_admin_audit
from app.models.integration_config_model import (
    get_integration_config,
    list_integration_configs,
    update_integration_validation_state,
    upsert_integration_config,
)
from app.utils.credential_crypto import (
    decrypt_credential,
    encrypt_credential,
    mask_credential,
)
from app.utils.errors import AppError, ConfigurationError, ValidationError

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 15.0
_VALIDATION_TIMEOUT_SECONDS = 8.0

SUPPORTED_PROVIDERS: dict[str, dict[str, str]] = {
    "watchmode": {
        "label": "Watchmode",
        "env_var": "WATCHMODE_API_KEY",
        "description": "Streaming availability & direct watch links",
    },
    "tmdb": {
        "label": "TMDB",
        "env_var": "TMDB_ACCESS_TOKEN",
        "description": "Movie & TV catalog, metadata, credits, and images",
    },
    "gemini": {
        "label": "Google Gemini",
        "env_var": "GEMINI_API_KEY",
        "description": "Primary AI provider for Gist, Assistant, and Quiz generation",
    },
    "groq": {
        "label": "Groq",
        "env_var": "GROQ_API_KEY",
        "description": "Fallback AI provider for Gist, Assistant, and Quiz generation",
    },
}

_cache_lock = threading.Lock()
_credential_cache: dict[str, tuple[float, int, str]] = {}
# provider -> (expires_monotonic, db_id, decrypted_or_env_key)

_provider_update_locks: dict[str, threading.Lock] = {
    name: threading.Lock() for name in SUPPORTED_PROVIDERS
}


def invalidate_integration_cache(provider: str | None = None) -> None:
    """Invalidate in-process cached credentials (and reset provider cooldowns where applicable)."""
    with _cache_lock:
        if provider:
            _credential_cache.pop(provider, None)
        else:
            _credential_cache.clear()

    if provider in (None, "watchmode"):
        try:
            from app.services.watchmode_service import reset_watchmode_runtime_state

            reset_watchmode_runtime_state()
        except Exception:
            pass

    if provider in (None, "gemini", "groq"):
        try:
            from app.services.ai_provider_service import clear_provider_cooldown

            if provider in ("gemini", "groq"):
                clear_provider_cooldown(provider)
            else:
                clear_provider_cooldown("gemini")
                clear_provider_cooldown("groq")
        except Exception:
            pass


def _validate_provider_name(provider: str) -> str:
    cleaned = str(provider or "").strip().lower()
    if cleaned not in SUPPORTED_PROVIDERS:
        raise ValidationError(
            message="Validation failed",
            errors={
                "provider": f"Unsupported provider. Choose one of: {', '.join(sorted(SUPPORTED_PROVIDERS))}."
            },
        )
    return cleaned


def _get_master_key() -> str:
    if not has_app_context():
        return ""
    return str(current_app.config.get("INTEGRATION_ENCRYPTION_KEY", "") or "").strip()


def _get_env_credential(provider: str) -> str:
    if not has_app_context():
        return ""
    env_var = SUPPORTED_PROVIDERS[provider]["env_var"]
    return str(current_app.config.get(env_var, "") or "").strip()


def get_active_credential(provider: str) -> str:
    """Return the active credential for ``provider`` (encrypted MongoDB override first, else env config)."""
    normalized = _validate_provider_name(provider)
    env_key = _get_env_credential(normalized)

    if not has_app_context() or not mongo.is_configured:
        return env_key

    try:
        db = mongo.get_db()
    except Exception:
        return env_key

    db_id = id(db)
    now_mono = time.monotonic()
    with _cache_lock:
        cached = _credential_cache.get(normalized)
        if cached and cached[0] > now_mono and cached[1] == db_id:
            return cached[2]

    resolved = env_key
    try:
        doc = get_integration_config(normalized, db=db)
        if doc and doc.get("active") and doc.get("encrypted_credential"):
            master_key = _get_master_key()
            if master_key:
                resolved = decrypt_credential(doc["encrypted_credential"], master_key)
            else:
                logger.warning(
                    "Stored integration override ignored because INTEGRATION_ENCRYPTION_KEY is missing",
                    extra={"provider": normalized},
                )
    except ConfigurationError:
        logger.error(
            "Failed to decrypt stored integration override; falling back to environment default",
            extra={"provider": normalized},
        )
        resolved = env_key
    except PyMongoError:
        resolved = env_key

    with _cache_lock:
        _credential_cache[normalized] = (now_mono + _CACHE_TTL_SECONDS, db_id, resolved)
    return resolved


def has_active_credential(provider: str) -> bool:
    """Return True if a non-empty credential is active for ``provider``."""
    return bool(get_active_credential(provider))


def validate_provider_credential(provider: str, candidate_key: str) -> dict[str, Any]:
    """Validate a candidate API key against a low-cost provider endpoint."""
    normalized = _validate_provider_name(provider)
    secret = str(candidate_key or "").strip()
    if not secret:
        return {
            "valid": False,
            "status": "invalid",
            "message": "API key must not be empty.",
        }

    try:
        if normalized == "tmdb":
            base = (
                str(current_app.config.get("TMDB_BASE_URL", "https://api.themoviedb.org/3")).rstrip("/")
                if has_app_context()
                else "https://api.themoviedb.org/3"
            )
            resp = requests.get(
                f"{base}/configuration",
                headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"},
                timeout=_VALIDATION_TIMEOUT_SECONDS,
            )
        elif normalized == "watchmode":
            base = (
                str(current_app.config.get("WATCHMODE_BASE_URL", "https://api.watchmode.com/v1")).rstrip("/")
                if has_app_context()
                else "https://api.watchmode.com/v1"
            )
            resp = requests.get(
                f"{base}/sources/",
                params={"apiKey": secret},
                timeout=_VALIDATION_TIMEOUT_SECONDS,
            )
        elif normalized == "gemini":
            resp = requests.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"pageSize": 1, "key": secret},
                timeout=_VALIDATION_TIMEOUT_SECONDS,
            )
        else:  # groq
            resp = requests.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"},
                timeout=_VALIDATION_TIMEOUT_SECONDS,
            )
    except requests.Timeout:
        return {
            "valid": False,
            "status": "timeout",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} validation timed out.",
        }
    except requests.RequestException:
        return {
            "valid": False,
            "status": "connectivity_error",
            "message": f"Unable to reach {SUPPORTED_PROVIDERS[normalized]['label']} API.",
        }

    status_code = resp.status_code
    if 200 <= status_code < 300:
        return {
            "valid": True,
            "status": "valid",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} credential validated successfully.",
        }

    body_lower = (resp.text or "")[:400].lower()
    if status_code in {401, 403} or (normalized == "gemini" and status_code == 400 and "api key" in body_lower):
        if "quota" in body_lower:
            return {
                "valid": False,
                "status": "quota_exhausted",
                "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} quota is exhausted for this key.",
            }
        return {
            "valid": False,
            "status": "invalid",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} rejected this API key (HTTP {status_code}).",
        }
    if status_code == 402:
        return {
            "valid": False,
            "status": "quota_exhausted",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} quota is exhausted (HTTP 402).",
        }
    if status_code == 429:
        return {
            "valid": False,
            "status": "rate_limited",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} rate limit or quota exceeded (HTTP 429).",
        }
    if status_code >= 500:
        return {
            "valid": False,
            "status": "provider_outage",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} returned upstream server error (HTTP {status_code}).",
        }
    return {
        "valid": False,
        "status": "error",
        "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} validation failed (HTTP {status_code}).",
    }


def _serialize_integration_summary(
    provider: str,
    doc: dict[str, Any] | None,
    *,
    env_key: str,
) -> dict[str, Any]:
    meta = SUPPORTED_PROVIDERS[provider]
    has_db_override = bool(doc and doc.get("active") and doc.get("encrypted_credential"))
    configured = has_db_override or bool(env_key)
    source = "database_override" if has_db_override else ("environment" if env_key else "unconfigured")
    masked = doc.get("masked_key") if has_db_override else (mask_credential(env_key) if env_key else "")
    last_validated = doc.get("last_validated_at") if doc else None
    updated_at = doc.get("updated_at") if doc else None
    return {
        "provider": provider,
        "label": meta["label"],
        "description": meta["description"],
        "configured": configured,
        "source": source,
        "masked_key": masked or None,
        "credential_version": int(doc.get("credential_version", 0)) if doc else 0,
        "validation_status": doc.get("validation_status", "untested") if doc else ("untested" if env_key else "unconfigured"),
        "last_validated_at": last_validated.isoformat() if hasattr(last_validated, "isoformat") else last_validated,
        "last_updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
        "last_error": doc.get("last_error") if doc else None,
        "updated_by": doc.get("updated_by") if doc else None,
        "can_rollback": bool(doc and doc.get("previous_encrypted_credential")),
        "previous_masked_key": doc.get("previous_masked_key") if doc else None,
        "quota_status": "unknown",
    }


def list_admin_integrations() -> list[dict[str, Any]]:
    """Return masked status for all supported external API providers."""
    docs_by_provider: dict[str, dict[str, Any]] = {}
    if mongo.is_configured:
        for doc in list_integration_configs():
            prov = str(doc.get("provider", "")).lower()
            if prov in SUPPORTED_PROVIDERS:
                docs_by_provider[prov] = doc

    return [
        _serialize_integration_summary(
            provider,
            docs_by_provider.get(provider),
            env_key=_get_env_credential(provider),
        )
        for provider in SUPPORTED_PROVIDERS
    ]


def validate_and_update_integration(
    provider: str,
    new_key: str,
    *,
    admin_id: str,
    admin_username: str | None = None,
) -> dict[str, Any]:
    """Validate a replacement key against the provider, then encrypt and activate it in MongoDB."""
    normalized = _validate_provider_name(provider)
    secret = str(new_key or "").strip()
    if not secret:
        raise ValidationError(
            message="Validation failed",
            errors={"api_key": "Replacement API key is required."},
        )

    master_key = _get_master_key()
    if not master_key:
        raise ConfigurationError(
            message="INTEGRATION_ENCRYPTION_KEY must be configured on the backend before saving runtime API keys."
        )

    lock = _provider_update_locks[normalized]
    with lock:
        validation = validate_provider_credential(normalized, secret)
        if not validation["valid"]:
            raise AppError(
                message=validation["message"],
                status_code=400 if validation["status"] == "invalid" else 502,
                code=f"INTEGRATION_{validation['status'].upper()}",
                details={"provider": normalized, "validation_status": validation["status"]},
            )

        db = mongo.get_db()
        existing = get_integration_config(normalized, db=db)
        next_version = int(existing.get("credential_version", 0)) + 1 if existing else 1

        previous_envelope = existing.get("encrypted_credential") if existing else None
        previous_masked = existing.get("masked_key") if existing else None

        # If replacing an env-only key for the first time, preserve an encrypted copy of it for rollback
        if previous_envelope is None:
            env_default = _get_env_credential(normalized)
            if env_default and env_default != secret:
                previous_envelope = encrypt_credential(env_default, master_key, key_version=0)
                previous_masked = mask_credential(env_default)

        new_envelope = encrypt_credential(secret, master_key, key_version=next_version)
        new_masked = mask_credential(secret)

        updated_doc = upsert_integration_config(
            normalized,
            encrypted_credential=new_envelope,
            previous_encrypted_credential=previous_envelope,
            credential_version=next_version,
            masked_key=new_masked,
            previous_masked_key=previous_masked,
            validation_status="valid",
            last_error=None,
            updated_by=admin_username or admin_id,
            db=db,
        )
        invalidate_integration_cache(normalized)

        record_admin_audit(
            admin_id=admin_id,
            admin_username=admin_username,
            action="integration_key_updated",
            target_type="integration",
            target_id=normalized,
            reason="Validated and activated runtime replacement API key",
            details={"credential_version": next_version, "masked_key": new_masked},
        )
        return _serialize_integration_summary(
            normalized, updated_doc, env_key=_get_env_credential(normalized)
        )


def test_integration_connection(
    provider: str,
    *,
    admin_id: str,
    admin_username: str | None = None,
) -> dict[str, Any]:
    """Test the currently active credential for ``provider`` without modifying it."""
    normalized = _validate_provider_name(provider)
    active_key = get_active_credential(normalized)
    if not active_key:
        return {
            "provider": normalized,
            "valid": False,
            "validation_status": "unconfigured",
            "message": f"{SUPPORTED_PROVIDERS[normalized]['label']} is not configured.",
        }

    result = validate_provider_credential(normalized, active_key)
    status = result["status"]
    last_error = None if result["valid"] else result["message"]
    if mongo.is_configured:
        existing = get_integration_config(normalized)
        if existing:
            update_integration_validation_state(
                normalized,
                validation_status=status,
                last_error=last_error,
            )

    record_admin_audit(
        admin_id=admin_id,
        admin_username=admin_username,
        action="integration_connection_tested",
        target_type="integration",
        target_id=normalized,
        reason="Administrator tested active integration credential",
        details={"validation_status": status},
    )
    return {
        "provider": normalized,
        "valid": result["valid"],
        "validation_status": status,
        "message": result["message"],
    }


def rollback_integration_credential(
    provider: str,
    *,
    admin_id: str,
    admin_username: str | None = None,
) -> dict[str, Any]:
    """Roll back ``provider`` to its stored previous encrypted credential."""
    normalized = _validate_provider_name(provider)
    master_key = _get_master_key()
    if not master_key:
        raise ConfigurationError(
            message="INTEGRATION_ENCRYPTION_KEY must be configured on the backend to roll back credentials."
        )

    lock = _provider_update_locks[normalized]
    with lock:
        db = mongo.get_db()
        existing = get_integration_config(normalized, db=db)
        if not existing or not existing.get("previous_encrypted_credential"):
            raise ValidationError(
                message="No previous credential is available to roll back.",
                errors={"provider": "No rollback credential stored for this provider."},
            )

        prev_envelope = existing["previous_encrypted_credential"]
        restored_secret = decrypt_credential(prev_envelope, master_key)
        validation = validate_provider_credential(normalized, restored_secret)

        next_version = int(existing.get("credential_version", 1)) + 1
        reencrypted = encrypt_credential(restored_secret, master_key, key_version=next_version)
        restored_masked = mask_credential(restored_secret)

        updated_doc = upsert_integration_config(
            normalized,
            encrypted_credential=reencrypted,
            previous_encrypted_credential=existing.get("encrypted_credential"),
            credential_version=next_version,
            masked_key=restored_masked,
            previous_masked_key=existing.get("masked_key"),
            validation_status=validation["status"],
            last_error=None if validation["valid"] else validation["message"],
            updated_by=admin_username or admin_id,
            db=db,
        )
        invalidate_integration_cache(normalized)

        record_admin_audit(
            admin_id=admin_id,
            admin_username=admin_username,
            action="integration_key_rolled_back",
            target_type="integration",
            target_id=normalized,
            reason="Administrator rolled back integration credential to previous version",
            details={"credential_version": next_version, "masked_key": restored_masked},
        )
        return _serialize_integration_summary(
            normalized, updated_doc, env_key=_get_env_credential(normalized)
        )
