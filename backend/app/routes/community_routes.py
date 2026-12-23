"""Community, membership, request, role, and channel routes (Stage 3)."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import require_auth
from app.services import community_service
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

community_bp = Blueprint("communities", __name__, url_prefix="/api/communities")


@community_bp.get("/joined")
@require_auth
def list_joined():
    items = community_service.list_joined_communities(g.current_user_id)
    return success_response(data={"items": items}, message="Joined communities retrieved.", status_code=200)


@community_bp.get("/discover")
@require_auth
def discover():
    q = request.args.get("q", "")
    page = request.args.get("page", 1, type=int)
    limit = request.args.get("limit", 20, type=int)
    data = community_service.discover_communities(g.current_user_id, query=q, page=page, limit=limit)
    return success_response(data=data, message="Public communities retrieved.", status_code=200)


@community_bp.post("")
@require_auth
@rate_limit("community_create", default_max=15, default_window=60)
def create_community():
    payload = validate_json_body(
        request,
        required_fields={"name"},
        allowed_fields={"name", "description", "icon", "visibility"},
    )
    comm = community_service.create_community(
        g.current_user_id,
        name=payload["name"],
        description=payload.get("description", ""),
        icon=payload.get("icon", ""),
        visibility=payload.get("visibility", "public"),
    )
    return success_response(data={"community": comm}, message="Community created.", status_code=201)


@community_bp.get("/<community_id>")
@require_auth
def get_community(community_id: str):
    comm = community_service.get_community_details(community_id, g.current_user_id)
    return success_response(data={"community": comm}, message="Community retrieved.", status_code=200)


@community_bp.patch("/<community_id>")
@require_auth
def update_community(community_id: str):
    payload = validate_json_body(
        request,
        allowed_fields={"name", "description", "icon", "visibility", "cinebot_enabled"},
    )
    comm = community_service.update_community(community_id, g.current_user_id, payload)
    return success_response(data={"community": comm}, message="Community updated.", status_code=200)


@community_bp.delete("/<community_id>")
@require_auth
def delete_community(community_id: str):
    data = community_service.delete_community(community_id, g.current_user_id)
    return success_response(data=data, message="Community deleted.", status_code=200)


@community_bp.post("/<community_id>/join")
@require_auth
def join_community(community_id: str):
    comm = community_service.join_public_community(community_id, g.current_user_id)
    return success_response(data={"community": comm}, message="Joined community.", status_code=200)


@community_bp.post("/<community_id>/leave")
@require_auth
def leave_community(community_id: str):
    data = community_service.leave_community(community_id, g.current_user_id)
    return success_response(data=data, message="Left community.", status_code=200)


@community_bp.post("/<community_id>/requests")
@require_auth
@rate_limit("community_request", default_max=20, default_window=60)
def request_membership(community_id: str):
    data = community_service.request_private_membership(community_id, g.current_user_id)
    return success_response(data=data, message="Membership request submitted.", status_code=201)


@community_bp.get("/<community_id>/requests")
@require_auth
def list_requests(community_id: str):
    items = community_service.list_membership_requests(community_id, g.current_user_id)
    return success_response(data={"items": items}, message="Membership requests retrieved.", status_code=200)


@community_bp.post("/<community_id>/requests/<request_id>")
@require_auth
def review_request(community_id: str, request_id: str):
    payload = validate_json_body(request, required_fields={"action"}, allowed_fields={"action"})
    data = community_service.review_membership_request(
        community_id, request_id, g.current_user_id, action=payload["action"]
    )
    return success_response(data=data, message="Membership request reviewed.", status_code=200)


@community_bp.post("/<community_id>/invite")
@require_auth
def invite_member(community_id: str):
    payload = validate_json_body(request, required_fields={"user_id"}, allowed_fields={"user_id"})
    data = community_service.invite_user_to_community(
        community_id, g.current_user_id, payload["user_id"]
    )
    return success_response(data=data, message="User added to community.", status_code=200)


@community_bp.get("/<community_id>/members")
@require_auth
def list_members(community_id: str):
    items = community_service.list_community_members(community_id, g.current_user_id)
    return success_response(data={"items": items}, message="Community members retrieved.", status_code=200)


@community_bp.patch("/<community_id>/members/<target_user_id>")
@require_auth
def update_member_role(community_id: str, target_user_id: str):
    payload = validate_json_body(request, required_fields={"role"}, allowed_fields={"role"})
    data = community_service.update_member_role(
        community_id, g.current_user_id, target_user_id, role=payload["role"]
    )
    return success_response(data=data, message="Member role updated.", status_code=200)


@community_bp.delete("/<community_id>/members/<target_user_id>")
@require_auth
def remove_member(community_id: str, target_user_id: str):
    data = community_service.remove_community_member(community_id, g.current_user_id, target_user_id)
    return success_response(data=data, message="Member removed.", status_code=200)


@community_bp.get("/<community_id>/channels")
@require_auth
def list_channels(community_id: str):
    items = community_service.list_community_channels(community_id, g.current_user_id)
    return success_response(data={"items": items}, message="Community channels retrieved.", status_code=200)


@community_bp.post("/<community_id>/channels")
@require_auth
def create_channel(community_id: str):
    payload = validate_json_body(
        request, required_fields={"name"}, allowed_fields={"name", "description"}
    )
    ch = community_service.create_channel(
        community_id,
        g.current_user_id,
        name=payload["name"],
        description=payload.get("description", ""),
    )
    return success_response(data={"channel": ch}, message="Channel created.", status_code=201)


@community_bp.patch("/<community_id>/channels/<channel_id>")
@require_auth
def update_channel(community_id: str, channel_id: str):
    payload = validate_json_body(request, allowed_fields={"name", "description"})
    ch = community_service.update_channel(community_id, channel_id, g.current_user_id, payload)
    return success_response(data={"channel": ch}, message="Channel updated.", status_code=200)


@community_bp.delete("/<community_id>/channels/<channel_id>")
@require_auth
def delete_channel(community_id: str, channel_id: str):
    data = community_service.delete_channel(community_id, channel_id, g.current_user_id)
    return success_response(data=data, message="Channel deleted.", status_code=200)
