"""Unified messaging and realtime SSE routes (Stage 1 foundation)."""

from __future__ import annotations

from flask import Blueprint, Response, g, request, stream_with_context

from app.middleware import require_auth
from app.models import require_conversation_member
from app.services import chat_service, cinebot_service, poll_service, realtime_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body, validate_object_id

chat_bp = Blueprint("chat", __name__, url_prefix="/api/chat")


@chat_bp.get("/conversations")
@require_auth
def list_conversations():
    """GET /api/chat/conversations - List authenticated user's conversations."""
    page = request.args.get("page", 1, type=int)
    limit = request.args.get("limit", 25, type=int)
    data = chat_service.list_user_conversations(g.current_user_id, page=page, limit=limit)
    resp, status = success_response(data=data, message="Conversations retrieved.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/direct")
@require_auth
@rate_limit("chat_create_direct", default_max=30, default_window=60)
def create_direct_conversation():
    """POST /api/chat/conversations/direct - Create or return a 1:1 DM."""
    payload = validate_json_body(request, required_fields={"target_user_id"}, allowed_fields={"target_user_id"})
    conv, created = chat_service.create_or_get_direct_conversation(
        g.current_user_id, payload["target_user_id"]
    )
    resp, status = success_response(
        data={"conversation": conv, "created": created},
        message="Direct conversation ready.",
        status_code=201 if created else 200,
    )
    return resp, status


@chat_bp.post("/conversations/group")
@require_auth
@rate_limit("chat_create_group", default_max=20, default_window=60)
def create_group_conversation():
    """POST /api/chat/conversations/group - Create a group conversation."""
    payload = validate_json_body(
        request,
        required_fields={"group_name", "participant_ids"},
        allowed_fields={"group_name", "participant_ids", "group_icon"},
    )
    conv = chat_service.create_group_conversation(
        g.current_user_id,
        group_name=payload["group_name"],
        participant_ids=payload["participant_ids"],
        group_icon=payload.get("group_icon"),
    )
    resp, status = success_response(
        data={"conversation": conv},
        message="Group conversation created.",
        status_code=201,
    )
    return resp, status


@chat_bp.get("/conversations/<conversation_id>")
@require_auth
def get_conversation(conversation_id: str):
    """GET /api/chat/conversations/<conversation_id> - Get conversation details."""
    conv = chat_service.get_conversation_details(conversation_id, g.current_user_id)
    resp, status = success_response(data={"conversation": conv}, message="Conversation retrieved.", status_code=200)
    return resp, status


@chat_bp.get("/requests")
@require_auth
def list_requests():
    """GET /api/chat/requests - List incoming and outgoing DM message requests."""
    data = chat_service.list_message_requests(g.current_user_id)
    resp, status = success_response(data=data, message="Message requests retrieved.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/request/accept")
@require_auth
@rate_limit("chat_request_respond", default_max=40, default_window=60)
def accept_request(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/request/accept - Accept DM request."""
    conv = chat_service.respond_to_message_request(conversation_id, g.current_user_id, action="accept")
    resp, status = success_response(data={"conversation": conv}, message="Message request accepted.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/request/decline")
@require_auth
@rate_limit("chat_request_respond", default_max=40, default_window=60)
def decline_request(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/request/decline - Decline DM request."""
    conv = chat_service.respond_to_message_request(conversation_id, g.current_user_id, action="decline")
    resp, status = success_response(data={"conversation": conv}, message="Message request declined.", status_code=200)
    return resp, status


@chat_bp.patch("/conversations/<conversation_id>")
@require_auth
def update_group(conversation_id: str):
    """PATCH /api/chat/conversations/<conversation_id> - Update group settings."""
    payload = validate_json_body(
        request,
        allowed_fields={"group_name", "group_icon", "cinebot_enabled"},
    )
    conv = chat_service.update_group_conversation(conversation_id, g.current_user_id, payload)
    resp, status = success_response(data={"conversation": conv}, message="Group updated.", status_code=200)
    return resp, status


@chat_bp.patch("/conversations/<conversation_id>/members/<target_user_id>")
@require_auth
def update_group_member_role(conversation_id: str, target_user_id: str):
    """PATCH /api/chat/conversations/<conversation_id>/members/<target_user_id> - Update role."""
    payload = validate_json_body(request, required_fields={"role"}, allowed_fields={"role"})
    data = chat_service.update_group_member_role(
        conversation_id,
        g.current_user_id,
        target_user_id,
        role=payload["role"],
    )
    resp, status = success_response(data=data, message="Member role updated.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/cinebot")
@require_auth
@rate_limit("chat_cinebot", default_max=30, default_window=60)
def invoke_cinebot(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/cinebot - Invoke CineBot action."""
    payload = validate_json_body(
        request,
        required_fields={"command"},
        allowed_fields={"command", "arg", "option_index"},
    )
    cmd = str(payload["command"]).strip().lower()
    if cmd == "quiz_answer":
        data = cinebot_service.answer_cinebot_quiz(
            conversation_id,
            g.current_user_id,
            option_index=int(payload.get("option_index", -1)),
        )
        resp, status = success_response(data=data, message="Quiz answer recorded.", status_code=200)
        return resp, status

    conv_doc, _ = require_conversation_member(conversation_id, g.current_user_id)
    from bson import ObjectId

    msg = cinebot_service.run_cinebot_command(
        conv_doc,
        actor_oid=ObjectId(str(g.current_user_id)),
        command=cmd,
        arg=str(payload.get("arg") or ""),
    )
    resp, status = success_response(data={"message": msg}, message="CineBot responded.", status_code=201)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/members")
@require_auth
def add_group_members(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/members - Add participants to a group."""
    payload = validate_json_body(request, required_fields={"participant_ids"}, allowed_fields={"participant_ids"})
    conv = chat_service.add_group_participants(
        conversation_id, g.current_user_id, payload["participant_ids"]
    )
    resp, status = success_response(data={"conversation": conv}, message="Participants added.", status_code=200)
    return resp, status


@chat_bp.delete("/conversations/<conversation_id>/members/<target_user_id>")
@require_auth
def remove_group_member(conversation_id: str, target_user_id: str):
    """DELETE /api/chat/conversations/<conversation_id>/members/<target_user_id> - Remove/leave group."""
    data = chat_service.remove_group_participant(conversation_id, g.current_user_id, target_user_id)
    resp, status = success_response(data=data, message="Participant removed.", status_code=200)
    return resp, status


@chat_bp.get("/conversations/<conversation_id>/messages")
@require_auth
def list_messages(conversation_id: str):
    """GET /api/chat/conversations/<conversation_id>/messages - Paginated message history."""
    limit = request.args.get("limit", 30, type=int)
    before_id = request.args.get("before_id")
    data = chat_service.list_conversation_messages(
        conversation_id, g.current_user_id, limit=limit, before_id=before_id
    )
    resp, status = success_response(data=data, message="Messages retrieved.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/messages")
@require_auth
@rate_limit("chat_send_message", default_max=60, default_window=60)
def send_message(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/messages - Send text/attachment message."""
    payload = validate_json_body(
        request,
        allowed_fields={"content", "attachments", "reply_to_id"},
    )
    msg = chat_service.send_message(
        conversation_id,
        g.current_user_id,
        content=payload.get("content", ""),
        attachments=payload.get("attachments"),
        reply_to_id=payload.get("reply_to_id"),
    )
    resp, status = success_response(data={"message": msg}, message="Message sent.", status_code=201)
    return resp, status


@chat_bp.patch("/conversations/<conversation_id>/messages/<message_id>")
@require_auth
def edit_message(conversation_id: str, message_id: str):
    """PATCH /api/chat/conversations/<conversation_id>/messages/<message_id> - Edit own message."""
    payload = validate_json_body(request, required_fields={"content"}, allowed_fields={"content"})
    msg = chat_service.edit_message(
        conversation_id, message_id, g.current_user_id, content=payload["content"]
    )
    resp, status = success_response(data={"message": msg}, message="Message updated.", status_code=200)
    return resp, status


@chat_bp.delete("/conversations/<conversation_id>/messages/<message_id>")
@require_auth
def delete_message(conversation_id: str, message_id: str):
    """DELETE /api/chat/conversations/<conversation_id>/messages/<message_id> - Soft-delete message."""
    msg = chat_service.delete_message(conversation_id, message_id, g.current_user_id)
    resp, status = success_response(data={"message": msg}, message="Message deleted.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/messages/<message_id>/reactions")
@require_auth
@rate_limit("chat_reaction", default_max=90, default_window=60)
def toggle_reaction(conversation_id: str, message_id: str):
    """POST /api/chat/conversations/<conversation_id>/messages/<message_id>/reactions - Toggle reaction."""
    payload = validate_json_body(request, required_fields={"emoji"}, allowed_fields={"emoji"})
    data = chat_service.toggle_message_reaction(
        conversation_id,
        message_id,
        g.current_user_id,
        emoji=payload["emoji"],
    )
    resp, status = success_response(data=data, message="Reaction updated.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/polls")
@require_auth
@rate_limit("chat_poll_create", default_max=20, default_window=60)
def create_poll(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/polls - Create a poll in group/channel."""
    payload = validate_json_body(
        request,
        required_fields={"question", "options"},
        allowed_fields={"question", "options", "allow_vote_change", "closes_at"},
    )
    data = poll_service.create_poll_in_conversation(
        conversation_id,
        g.current_user_id,
        question=payload["question"],
        options=payload["options"],
        allow_vote_change=bool(payload.get("allow_vote_change", False)),
        closes_at=payload.get("closes_at"),
    )
    resp, status = success_response(data=data, message="Poll created.", status_code=201)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/polls/<poll_id>/vote")
@require_auth
@rate_limit("chat_poll_vote", default_max=60, default_window=60)
def vote_poll(conversation_id: str, poll_id: str):
    """POST /api/chat/conversations/<conversation_id>/polls/<poll_id>/vote - Cast or change vote."""
    payload = validate_json_body(request, required_fields={"option_id"}, allowed_fields={"option_id"})
    data = poll_service.vote_in_poll(
        conversation_id,
        poll_id,
        g.current_user_id,
        option_id=payload["option_id"],
    )
    resp, status = success_response(data=data, message="Vote recorded.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/read")
@require_auth
def mark_read(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/read - Update read state."""
    payload = validate_json_body(request, allowed_fields={"message_id"}) if request.data else {}
    data = chat_service.mark_conversation_read(
        conversation_id, g.current_user_id, message_id=payload.get("message_id")
    )
    resp, status = success_response(data=data, message="Conversation marked as read.", status_code=200)
    return resp, status


@chat_bp.post("/conversations/<conversation_id>/typing")
@require_auth
@rate_limit("chat_typing", default_max=60, default_window=60)
def typing_indicator(conversation_id: str):
    """POST /api/chat/conversations/<conversation_id>/typing - Emit typing indicator event."""
    payload = validate_json_body(request, allowed_fields={"is_typing"}) if request.data else {}
    conv_doc, _ = require_conversation_member(conversation_id, g.current_user_id)
    is_typing = bool(payload.get("is_typing", True))
    realtime_service.publish_chat_event(
        conv_doc["_id"],
        "typing.start" if is_typing else "typing.stop",
        {"user_id": g.current_user_id, "is_typing": is_typing},
        actor_id=validate_object_id(g.current_user_id, "user_id"),
    )
    resp, status = success_response(data={"is_typing": is_typing}, message="Typing state updated.", status_code=200)
    return resp, status


@chat_bp.get("/events")
@require_auth
def stream_events():
    """GET /api/chat/events - Authenticated SSE stream for authorized conversations."""
    uid = validate_object_id(g.current_user_id, "user_id")
    requested_conv_id = request.args.get("conversation_id")
    if requested_conv_id:
        conv_doc, _ = require_conversation_member(requested_conv_id, uid)
        authorized_ids = [conv_doc["_id"]]
    else:
        authorized_ids = chat_service.list_authorized_conversation_ids(uid)

    since_raw = request.args.get("since_id") or request.headers.get("Last-Event-ID")
    since_oid = validate_object_id(since_raw, "since_id") if since_raw and since_raw != "0" else None
    once = str(request.args.get("once", "")).strip() in {"1", "true", "yes"}

    stream = realtime_service.iter_authorized_events(
        uid,
        authorized_ids,
        since_id=since_oid,
        once=once,
    )
    return Response(
        stream_with_context(stream),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
