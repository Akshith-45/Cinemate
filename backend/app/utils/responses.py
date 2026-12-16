"""Consistent JSON response helpers for REST API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from flask import Response, g, has_request_context, jsonify


def _current_request_id() -> str | None:
    if has_request_context() and hasattr(g, "request_id"):
        return str(g.request_id)
    return None


def success_response(
    data: Any = None,
    message: str = "OK",
    status_code: int = 200,
    meta: dict[str, Any] | None = None,
) -> tuple[Response, int]:
    """Return a standardised JSON success envelope."""
    payload: dict[str, Any] = {
        "success": True,
        "status": "success",
        "message": message,
        "data": data if data is not None else {},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    request_id = _current_request_id()
    combined_meta = dict(meta) if meta else {}
    if request_id:
        combined_meta["request_id"] = request_id
    if combined_meta:
        payload["meta"] = combined_meta

    return jsonify(payload), status_code


def error_response(
    code: str,
    message: str,
    status_code: int = 500,
    details: dict[str, Any] | None = None,
    errors: dict[str, str] | None = None,
) -> tuple[Response, int]:
    """Return a standardised JSON error envelope without exposing secrets."""
    error_body: dict[str, Any] = {
        "code": code,
        "message": message,
    }
    if details:
        error_body["details"] = details

    payload: dict[str, Any] = {
        "success": False,
        "status": "error",
        "message": message,
        "error": error_body,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if errors:
        payload["errors"] = errors

    request_id = _current_request_id()
    if request_id:
        payload["meta"] = {"request_id": request_id}

    return jsonify(payload), status_code
