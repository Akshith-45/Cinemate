"""Movie and TV collection management, browsing, sharing, and reordering routes."""

from __future__ import annotations

from flask import Blueprint, g, request

from app.middleware import optional_auth, require_auth
from app.services import collection_service
from app.utils.errors import ValidationError
from app.utils.rate_limit import rate_limit
from app.utils.responses import success_response
from app.utils.validators import validate_json_body

collection_bp = Blueprint("collections", __name__, url_prefix="/api/collections")


@collection_bp.get("")
@optional_auth
@rate_limit("collections_browse", default_max=60, default_window=60)
def browse_public_collections():
    """GET /api/collections - Browse and search public collections."""
    viewer_id = getattr(g, "current_user_id", None)
    data = collection_service.browse_public_collections(
        search=request.args.get("search", ""),
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 12),
        viewer_user_id=viewer_id,
    )
    return success_response(
        data=data,
        message="Public collections retrieved.",
        status_code=200,
    )


@collection_bp.get("/mine")
@require_auth
@rate_limit("collections_mine", default_max=60, default_window=60)
def list_my_collections():
    """GET /api/collections/mine - List the authenticated user's collections."""
    data = collection_service.list_user_collections(
        g.current_user_id,
        viewer_user_id=g.current_user_id,
        page=request.args.get("page", 1),
        limit=request.args.get("limit", 20),
    )
    return success_response(
        data=data,
        message="User collections retrieved.",
        status_code=200,
    )


@collection_bp.post("")
@require_auth
@rate_limit("collections_write", default_max=30, default_window=60)
def create_collection():
    """POST /api/collections - Create a new collection."""
    payload = validate_json_body(
        request,
        required_fields={"title"},
        allowed_fields={"title", "description", "cover_image_url", "visibility"},
    )
    created = collection_service.create_collection(g.current_user_id, payload)
    return success_response(
        data={"collection": created},
        message="Collection created.",
        status_code=201,
    )


@collection_bp.get("/<collection_ref>")
@optional_auth
@rate_limit("collections_detail", default_max=60, default_window=60)
def get_collection_detail(collection_ref: str):
    """GET /api/collections/<collection_ref> - Retrieve a collection by ID or share slug."""
    viewer_id = getattr(g, "current_user_id", None)
    col = collection_service.get_collection(collection_ref, viewer_user_id=viewer_id)
    return success_response(
        data={"collection": col},
        message="Collection retrieved.",
        status_code=200,
    )


@collection_bp.put("/<collection_id>")
@require_auth
@rate_limit("collections_write", default_max=30, default_window=60)
def update_collection(collection_id: str):
    """PUT /api/collections/<collection_id> - Update an owned collection."""
    payload = validate_json_body(
        request,
        allowed_fields={"title", "description", "cover_image_url", "visibility"},
    )
    updated = collection_service.update_collection(g.current_user_id, collection_id, payload)
    return success_response(
        data={"collection": updated},
        message="Collection updated.",
        status_code=200,
    )


@collection_bp.delete("/<collection_id>")
@require_auth
@rate_limit("collections_write", default_max=30, default_window=60)
def delete_collection(collection_id: str):
    """DELETE /api/collections/<collection_id> - Delete an owned collection."""
    result = collection_service.delete_collection(g.current_user_id, collection_id)
    return success_response(
        data=result,
        message="Collection deleted.",
        status_code=200,
    )


@collection_bp.post("/<collection_id>/items")
@require_auth
@rate_limit("collections_items_write", default_max=40, default_window=60)
def add_collection_item(collection_id: str):
    """POST /api/collections/<collection_id>/items - Add a movie or TV show to a collection."""
    payload = validate_json_body(
        request,
        required_fields={"tmdb_id"},
        allowed_fields={
            "tmdb_id",
            "media_type",
            "title",
            "release_year",
            "poster_path",
            "genre_ids",
            "note",
        },
    )
    updated = collection_service.add_collection_item(g.current_user_id, collection_id, payload)
    return success_response(
        data={"collection": updated},
        message="Title added to collection.",
        status_code=201,
    )


@collection_bp.delete("/<collection_id>/items/<media_type>/<int:tmdb_id>")
@require_auth
@rate_limit("collections_items_write", default_max=40, default_window=60)
def remove_collection_item_typed(collection_id: str, media_type: str, tmdb_id: int):
    """DELETE /api/collections/<collection_id>/items/<media_type>/<tmdb_id> - Unambiguously remove an item."""
    updated = collection_service.remove_collection_item(
        g.current_user_id,
        collection_id,
        tmdb_id,
        media_type,
    )
    return success_response(
        data={"collection": updated},
        message="Title removed from collection.",
        status_code=200,
    )


@collection_bp.delete("/<collection_id>/items/<int:tmdb_id>")
@require_auth
@rate_limit("collections_items_write", default_max=40, default_window=60)
def remove_collection_item(collection_id: str, tmdb_id: int):
    """DELETE /api/collections/<collection_id>/items/<tmdb_id>?media_type=movie|tv - Remove an item."""
    media_type = request.args.get("media_type")
    if not media_type:
        raise ValidationError(
            message="Validation failed",
            errors={"media_type": "media_type query parameter ('movie' or 'tv') is required."},
        )
    updated = collection_service.remove_collection_item(
        g.current_user_id,
        collection_id,
        tmdb_id,
        media_type,
    )
    return success_response(
        data={"collection": updated},
        message="Title removed from collection.",
        status_code=200,
    )


@collection_bp.put("/<collection_id>/reorder")
@require_auth
@rate_limit("collections_items_write", default_max=40, default_window=60)
def reorder_collection_items(collection_id: str):
    """PUT /api/collections/<collection_id>/reorder - Manually reorder collection items."""
    payload = validate_json_body(
        request,
        required_fields={"items"},
        allowed_fields={"items"},
    )
    updated = collection_service.reorder_collection_items(
        g.current_user_id,
        collection_id,
        payload.get("items"),
    )
    return success_response(
        data={"collection": updated},
        message="Collection order updated.",
        status_code=200,
    )
