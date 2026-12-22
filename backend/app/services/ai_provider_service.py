"""Central AI provider management, health monitoring, latency/quota tracking, and cooldown recovery (Phase 5.4)."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from flask import current_app, has_app_context

from app.extensions import mongo
from app.models import SYSTEM_SETTINGS_COLLECTION, utc_now

logger = logging.getLogger(__name__)

VALID_AI_PROVIDERS: frozenset[str] = frozenset({"gemini", "groq"})
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
_COOLDOWN_SECONDS = 120

_metrics_lock = threading.Lock()


def _default_provider_state() -> dict[str, Any]:
    return {
        "requests": 0,
        "successes": 0,
        "failures": 0,
        "consecutive_failures": 0,
        "last_latency_ms": None,
        "total_latency_ms": 0.0,
        "last_error_category": None,
        "last_error_at": None,
        "cooldown_until": None,
        "error_counts": {
            "timeout": 0,
            "rate_limit": 0,
            "quota": 0,
            "auth_or_config": 0,
            "server_error": 0,
            "network": 0,
            "invalid_response": 0,
            "other": 0,
        },
    }


_PROVIDER_METRICS: dict[str, dict[str, Any]] = {
    "gemini": _default_provider_state(),
    "groq": _default_provider_state(),
}

_TASK_METRICS: dict[str, int] = {
    "fallback_count": 0,
    "gist_requests": 0,
    "gist_successes": 0,
    "gist_failures": 0,
    "quiz_requests": 0,
    "quiz_successes": 0,
    "quiz_failures": 0,
    "quiz_validation_rejections": 0,
}


def reset_ai_metrics() -> None:
    """Reset in-memory AI telemetry (for deterministic tests)."""
    with _metrics_lock:
        _PROVIDER_METRICS["gemini"] = _default_provider_state()
        _PROVIDER_METRICS["groq"] = _default_provider_state()
        for k in list(_TASK_METRICS.keys()):
            _TASK_METRICS[k] = 0


def categorize_ai_error(exc: Exception) -> str:
    """Classify provider exceptions into safe, non-secret error categories."""
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        status = exc.response.status_code
        if status == 429:
            return "rate_limit"
        if status in {402, 403} and "quota" in (exc.response.text or "").lower():
            return "quota"
        if status in {401, 403}:
            return "auth_or_config"
        if status in {400, 404}:
            return "auth_or_config"
        if status in {408, 504}:
            return "timeout"
        if status >= 500:
            return "server_error"
    if isinstance(exc, requests.RequestException):
        return "network"
    msg = str(exc).lower()
    if "quota" in msg:
        return "quota"
    if "rate" in msg and "limit" in msg:
        return "rate_limit"
    if "not configured" in msg:
        return "auth_or_config"
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return "invalid_response"
    return "other"


def get_provider_priority() -> tuple[str, str]:
    """Return configured (primary_provider, fallback_provider) from DB override or Flask config."""
    primary = "gemini"
    fallback = "groq"
    if has_app_context():
        primary = str(current_app.config.get("PRIMARY_AI_PROVIDER", "gemini") or "gemini").strip().lower()
        fallback = str(current_app.config.get("FALLBACK_AI_PROVIDER", "groq") or "groq").strip().lower()
        try:
            db = mongo.get_db()
            doc = db[SYSTEM_SETTINGS_COLLECTION].find_one({"_id": "ai_config"})
            if doc:
                if doc.get("primary_provider") in VALID_AI_PROVIDERS:
                    primary = doc["primary_provider"]
                fb_val = doc.get("fallback_provider")
                if fb_val in VALID_AI_PROVIDERS or fb_val == "none":
                    fallback = fb_val
        except Exception:
            pass

    if primary not in VALID_AI_PROVIDERS:
        primary = "gemini"
    if fallback == primary or fallback == "none" or fallback not in VALID_AI_PROVIDERS:
        fallback = "none" if fallback == "none" else ("groq" if primary == "gemini" else "gemini")
    return primary, fallback


def update_provider_priority(primary: str, fallback: str, *, admin_id: str) -> dict[str, str]:
    """Persist updated AI provider priority in system_settings (never touches API keys)."""
    p = str(primary or "").strip().lower()
    f = str(fallback or "none").strip().lower()
    if p not in VALID_AI_PROVIDERS:
        raise ValueError("primary_provider must be 'gemini' or 'groq'.")
    if f != "none" and f not in VALID_AI_PROVIDERS:
        raise ValueError("fallback_provider must be 'gemini', 'groq', or 'none'.")
    if f == p:
        raise ValueError("fallback_provider cannot be the same as primary_provider.")

    db = mongo.get_db()
    db[SYSTEM_SETTINGS_COLLECTION].update_one(
        {"_id": "ai_config"},
        {
            "$set": {
                "primary_provider": p,
                "fallback_provider": f,
                "updated_at": utc_now(),
                "updated_by": str(admin_id),
            }
        },
        upsert=True,
    )
    return {"primary_provider": p, "fallback_provider": f}


def clear_provider_cooldown(provider: str) -> None:
    """Clear any active failure cooldown for ``provider`` (e.g. after runtime key rotation)."""
    with _metrics_lock:
        state = _PROVIDER_METRICS.get(provider)
        if state:
            state["cooldown_until"] = None
            state["consecutive_failures"] = 0


def is_provider_in_cooldown(provider: str) -> bool:
    """Return True if provider is currently in temporary failure cooldown (auto-recovers on expiry)."""
    with _metrics_lock:
        state = _PROVIDER_METRICS.get(provider)
        if not state or not state.get("cooldown_until"):
            return False
        now = datetime.now(timezone.utc)
        if now >= state["cooldown_until"]:
            state["cooldown_until"] = None
            return False
        return True


def record_provider_success(provider: str, *, latency_ms: float, task_type: str | None = None) -> None:
    """Record a successful AI provider call and clear cooldown."""
    with _metrics_lock:
        state = _PROVIDER_METRICS.setdefault(provider, _default_provider_state())
        state["requests"] += 1
        state["successes"] += 1
        state["consecutive_failures"] = 0
        state["cooldown_until"] = None
        state["last_latency_ms"] = round(float(latency_ms), 2)
        state["total_latency_ms"] += float(latency_ms)
        if task_type == "gist":
            _TASK_METRICS["gist_requests"] += 1
            _TASK_METRICS["gist_successes"] += 1
        elif task_type == "quiz":
            _TASK_METRICS["quiz_requests"] += 1
            _TASK_METRICS["quiz_successes"] += 1


def record_provider_failure(
    provider: str,
    exc: Exception,
    *,
    latency_ms: float = 0.0,
    task_type: str | None = None,
) -> str:
    """Record a failed AI provider call, categorize error, and trigger cooldown on rate/quota/repeated failure."""
    category = categorize_ai_error(exc)
    now = datetime.now(timezone.utc)
    with _metrics_lock:
        state = _PROVIDER_METRICS.setdefault(provider, _default_provider_state())
        state["requests"] += 1
        state["failures"] += 1
        state["consecutive_failures"] += 1
        state["last_latency_ms"] = round(float(latency_ms), 2) if latency_ms > 0 else state["last_latency_ms"]
        state["last_error_category"] = category
        state["last_error_at"] = now.isoformat()
        state["error_counts"][category] = state["error_counts"].get(category, 0) + 1
        if category in {"rate_limit", "quota"} or (
            category in {"timeout", "network", "server_error"} and state["consecutive_failures"] >= 3
        ):
            state["cooldown_until"] = now + timedelta(seconds=_COOLDOWN_SECONDS)

        if task_type == "gist":
            _TASK_METRICS["gist_requests"] += 1
            _TASK_METRICS["gist_failures"] += 1
        elif task_type == "quiz":
            _TASK_METRICS["quiz_requests"] += 1
            _TASK_METRICS["quiz_failures"] += 1
    return category


def record_fallback_used() -> None:
    with _metrics_lock:
        _TASK_METRICS["fallback_count"] += 1


def record_quiz_validation_rejections(count: int) -> None:
    if count > 0:
        with _metrics_lock:
            _TASK_METRICS["quiz_validation_rejections"] += int(count)


def _is_provider_configured(provider: str) -> bool:
    if not has_app_context():
        return False
    from app.services.integration_config_service import has_active_credential

    return has_active_credential(provider)


def run_provider_health_check(provider: str) -> dict[str, Any]:
    """Perform a lightweight, bounded connectivity check without exposing API keys."""
    if provider not in VALID_AI_PROVIDERS:
        raise ValueError("Unsupported AI provider.")
    if not _is_provider_configured(provider):
        return {"provider": provider, "status": "unconfigured", "latency_ms": None}

    from app.services.integration_config_service import get_active_credential

    t0 = time.perf_counter()
    try:
        if provider == "gemini":
            api_key = get_active_credential("gemini")
            res = requests.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": api_key},
                timeout=6,
            )
        else:
            api_key = get_active_credential("groq")
            res = requests.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=6,
            )
        res.raise_for_status()
        latency = round((time.perf_counter() - t0) * 1000, 2)
        record_provider_success(provider, latency_ms=latency)
        return {"provider": provider, "status": "healthy", "latency_ms": latency}
    except Exception as exc:
        latency = round((time.perf_counter() - t0) * 1000, 2)
        cat = record_provider_failure(provider, exc, latency_ms=latency)
        return {"provider": provider, "status": "degraded", "error_category": cat, "latency_ms": latency}


def get_ai_status_snapshot() -> dict[str, Any]:
    """Return safe, secret-free AI provider health, latency, error, and task statistics."""
    primary, fallback = get_provider_priority()
    now = datetime.now(timezone.utc)
    providers_out: dict[str, Any] = {}

    with _metrics_lock:
        for pname in ("gemini", "groq"):
            st = _PROVIDER_METRICS.get(pname) or _default_provider_state()
            configured = _is_provider_configured(pname)
            cd_until = st.get("cooldown_until")
            in_cooldown = bool(cd_until and now < cd_until)
            if not configured:
                health = "unconfigured"
            elif in_cooldown:
                health = "cooldown"
            elif st["consecutive_failures"] > 0:
                health = "degraded"
            else:
                health = "healthy"

            succ = st["successes"]
            avg_lat = round(st["total_latency_ms"] / succ, 2) if succ > 0 else None
            providers_out[pname] = {
                "configured": configured,
                "status": health,
                "requests": st["requests"],
                "successes": st["successes"],
                "failures": st["failures"],
                "consecutive_failures": st["consecutive_failures"],
                "avg_latency_ms": avg_lat,
                "last_latency_ms": st["last_latency_ms"],
                "last_error_category": st["last_error_category"],
                "last_error_at": st["last_error_at"],
                "cooldown_until": cd_until.isoformat() if in_cooldown else None,
                "error_counts": dict(st["error_counts"]),
            }
        tasks_out = dict(_TASK_METRICS)

    return {
        "primary_provider": primary,
        "fallback_provider": fallback,
        "providers": providers_out,
        "tasks": tasks_out,
    }
