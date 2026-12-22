"""Conversational CineMate AI Assistant API routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth
from app.services import assistant_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

assistant_bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")


@assistant_bp.post("/chat")
@optional_auth
@rate_limit("assistant_chat", default_max=20, default_window=60)
def chat_route():
    """POST /api/assistant/chat - Conversational movie discovery assistant."""
    payload = validate_json_body(
        request,
        required_fields={"message"},
        allowed_fields={"message", "history"},
    )
    user_id = getattr(g, "current_user_id", None)
    data = assistant_service.chat_with_assistant(
        payload.get("message"),
        user_id=user_id,
        history=payload.get("history"),
    )
    return success_response(data=data, message="Assistant response generated.", status_code=200)
