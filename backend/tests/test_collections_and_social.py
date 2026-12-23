"""Tests for Phase 4.3: Collections, Social Networking, and Upcoming Title Eligibility."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import upsert_cache_entry
from app.services import preference_service, tmdb_service


def _login_user(client, monkeypatch, *, sub: str, email: str, name: str, username: str | None = None):
    token_nonce_holder = {"nonce": ""}

    def fake_verify_oauth2_token(token, req, audience):
        return {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "https://example.com/avatar.png",
            "nonce": token_nonce_holder["nonce"],
        }

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        fake_verify_oauth2_token,
    )
    init_res = client.get("/api/auth/google/init")
    init_data = init_res.get_json()["data"]
    token_nonce_holder["nonce"] = init_data["nonce"]
    login_res = client.post(
        "/api/auth/google",
        json={"id_token": f"token-{sub}", "state": init_data["state"]},
    )
    assert login_res.status_code in {200, 201}
    payload = login_res.get_json()["data"]
    user = payload["user"]
    csrf = payload["csrf_token"]

    if username:
        res = client.patch(
            "/api/users/username",
            json={"username": username},
            headers={"X-CSRF-Token": csrf},
        )
        assert res.status_code == 200
        user = res.get_json()["data"]["user"]
    return user, csrf


def test_collections_crud_items_reorder_and_visibility(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()

    user_a, csrf_a = _login_user(
        client_a, monkeypatch, sub="col-a", email="cola@example.com", name="Alice", username="alice_col"
    )
    user_b, csrf_b = _login_user(
        client_b, monkeypatch, sub="col-b", email="colb@example.com", name="Bob", username="bob_col"
    )

    # Create public collection
    create_res = client_a.post(
        "/api/collections",
        json={
            "title": "Mind-Bending Sci-Fi",
            "description": "Films and shows that twist reality",
            "cover_image_url": "https://image.tmdb.org/t/p/w500/cover.jpg",
            "visibility": "public",
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert create_res.status_code == 201
    col = create_res.get_json()["data"]["collection"]
    col_id = col["id"]
    share_slug = col["share_slug"]
    assert col["title"] == "Mind-Bending Sci-Fi"
    assert col["visibility"] == "public"
    assert share_slug

    # Add movie and TV show with the same TMDB ID -> distinct items
    add1 = client_a.post(
        f"/api/collections/{col_id}/items",
        json={"tmdb_id": 27205, "media_type": "movie", "title": "Inception", "release_year": 2010},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert add1.status_code == 201
    assert add1.get_json()["data"]["collection"]["items_count"] == 1

    add2 = client_a.post(
        f"/api/collections/{col_id}/items",
        json={"tmdb_id": 27205, "media_type": "tv", "title": "Inception Series", "release_year": 2020},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert add2.status_code == 201
    assert add2.get_json()["data"]["collection"]["items_count"] == 2

    # Duplicate movie entry blocked
    dup_res = client_a.post(
        f"/api/collections/{col_id}/items",
        json={"tmdb_id": 27205, "media_type": "movie", "title": "Inception"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert dup_res.status_code == 409

    # Manual reorder
    reorder_res = client_a.put(
        f"/api/collections/{col_id}/reorder",
        json={
            "items": [
                {"tmdb_id": 27205, "media_type": "tv"},
                {"tmdb_id": 27205, "media_type": "movie"},
            ]
        },
        headers={"X-CSRF-Token": csrf_a},
    )
    assert reorder_res.status_code == 200
    reordered_items = reorder_res.get_json()["data"]["collection"]["items"]
    assert [it["media_type"] for it in reordered_items] == ["tv", "movie"]
    assert [it["position"] for it in reordered_items] == [0, 1]

    # Public share link works for another user and anonymous visitor
    anon_client = db_app.test_client()
    share_res = anon_client.get(f"/api/collections/{share_slug}")
    assert share_res.status_code == 200
    assert share_res.get_json()["data"]["collection"]["id"] == col_id

    # Browse & search public collections (with string query-param pagination)
    browse_res = anon_client.get("/api/collections?search=Mind-Bending&page=1&limit=12")
    assert browse_res.status_code == 200
    assert len(browse_res.get_json()["data"]["items"]) == 1

    # Non-owner cannot edit or delete
    forbid_edit = client_b.put(
        f"/api/collections/{col_id}",
        json={"title": "Hacked"},
        headers={"X-CSRF-Token": csrf_b},
    )
    assert forbid_edit.status_code == 403

    # Owner switches collection to private
    priv_res = client_a.put(
        f"/api/collections/{col_id}",
        json={"visibility": "private"},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert priv_res.status_code == 200
    assert priv_res.get_json()["data"]["collection"]["visibility"] == "private"

    # Private collection is hidden from other users, anonymous visitors, and public browse
    assert client_b.get(f"/api/collections/{col_id}").status_code == 403
    assert anon_client.get(f"/api/collections/{share_slug}").status_code == 403
    assert len(anon_client.get("/api/collections").get_json()["data"]["items"]) == 0
    assert len(client_b.get(f"/api/users/{user_a['id']}/collections").get_json()["data"]["items"]) == 0
    # Owner still sees it
    assert len(client_a.get("/api/collections/mine").get_json()["data"]["items"]) == 1

    # Ambiguous DELETE without media_type is rejected (400)
    ambig_del = client_a.delete(
        f"/api/collections/{col_id}/items/27205",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert ambig_del.status_code == 400

    # Unambiguous DELETE removes only tv while keeping movie with same TMDB ID
    rem_res = client_a.delete(
        f"/api/collections/{col_id}/items/tv/27205",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert rem_res.status_code == 200
    remaining_items = rem_res.get_json()["data"]["collection"]["items"]
    assert len(remaining_items) == 1
    assert remaining_items[0]["media_type"] == "movie"

    del_res = client_a.delete(f"/api/collections/{col_id}", headers={"X-CSRF-Token": csrf_a})
    assert del_res.status_code == 200
    assert client_a.get(f"/api/collections/{col_id}").status_code == 404


def test_upcoming_title_eligibility_rules(db_app, monkeypatch):
    client = db_app.test_client()
    _, csrf = _login_user(
        client, monkeypatch, sub="upc-1", email="upc@example.com", name="Upcoming Tester", username="upc_tester"
    )

    future_date = (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat()
    with db_app.app_context():
        cache_key = tmdb_service.build_cache_key("/movie/999001", {"language": "en-US"})
        upsert_cache_entry(
            cache_key=cache_key,
            endpoint="/movie/999001",
            query_params={"language": "en-US"},
            response_data={
                "id": 999001,
                "title": "Future Epic",
                "release_date": future_date,
                "status": "Planned",
                "genre_ids": [878],
            },
            ttl_seconds=3600,
        )

    # Create collection and add upcoming movie -> ALLOWED
    col_res = client.post(
        "/api/collections",
        json={"title": "Most Anticipated", "visibility": "public"},
        headers={"X-CSRF-Token": csrf},
    )
    col_id = col_res.get_json()["data"]["collection"]["id"]
    add_res = client.post(
        f"/api/collections/{col_id}/items",
        json={"tmdb_id": 999001, "media_type": "movie", "title": "Future Epic"},
        headers={"X-CSRF-Token": csrf},
    )
    assert add_res.status_code == 201

    # Mark upcoming movie as watched -> BLOCKED (400 VALIDATION_ERROR)
    watch_res = client.put(
        "/api/activity/movies/999001/watched",
        json={"media_type": "movie"},
        headers={"X-CSRF-Token": csrf},
    )
    assert watch_res.status_code == 400

    # Rewatch upcoming movie -> BLOCKED (400 VALIDATION_ERROR)
    rewatch_res = client.post(
        "/api/activity/movies/999001/rewatch",
        json={"media_type": "movie"},
        headers={"X-CSRF-Token": csrf},
    )
    assert rewatch_res.status_code == 400

    # Review upcoming movie -> BLOCKED (400 VALIDATION_ERROR)
    review_res = client.post(
        "/api/movies/999001/reviews",
        json={"media_type": "movie", "title": "Early thoughts", "body": "Looks promising!"},
        headers={"X-CSRF-Token": csrf},
    )
    assert review_res.status_code == 400

    # Rate upcoming movie -> BLOCKED (400 VALIDATION_ERROR)
    rate_res = client.put(
        "/api/activity/movies/999001/rating",
        json={"media_type": "movie", "rating": 8.5},
        headers={"X-CSRF-Token": csrf},
    )
    assert rate_res.status_code == 400

    # Add upcoming movie to watchlist -> ALLOWED (200)
    watchlist_res = client.put(
        "/api/activity/movies/999001/watchlist",
        json={"media_type": "movie"},
        headers={"X-CSRF-Token": csrf},
    )
    assert watchlist_res.status_code == 200
    assert watchlist_res.get_json()["data"]["activity"]["in_watchlist"] is True


def test_social_follow_search_suggestions_and_privacy(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()
    client_c = db_app.test_client()

    user_a, csrf_a = _login_user(
        client_a, monkeypatch, sub="soc-a", email="soca@example.com", name="Aarav Mehta", username="aarav_m"
    )
    user_b, csrf_b = _login_user(
        client_b, monkeypatch, sub="soc-b", email="socb@example.com", name="Diya Kapoor", username="diya_k"
    )
    user_c, csrf_c = _login_user(
        client_c, monkeypatch, sub="soc-c", email="socc@example.com", name="Private User", username="hidden_c"
    )

    # Make user C private
    assert (
        client_c.patch(
            "/api/users/privacy",
            json={"profile_visibility": "private"},
            headers={"X-CSRF-Token": csrf_c},
        ).status_code
        == 200
    )

    # Give A and B overlapping genre preferences for Phase 3.5 compatibility
    assert (
        client_a.put(
            "/api/preferences",
            json={"genres": {"positive": [{"id": 878, "label": "Science Fiction", "weight": 1.0}]}},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 200
    )
    assert (
        client_b.put(
            "/api/preferences",
            json={"genres": {"positive": [{"id": 878, "label": "Science Fiction", "weight": 0.9}]}},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 200
    )

    # Self-follow prevented
    self_res = client_a.post(
        f"/api/users/{user_a['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert self_res.status_code == 400

    # Private user follow creates a pending follow request (Instagram-style)
    priv_follow = client_a.post(
        f"/api/users/{user_c['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert priv_follow.status_code == 201
    priv_follow_data = priv_follow.get_json()["data"]
    assert priv_follow_data["is_following"] is False
    assert priv_follow_data["request_pending"] is True
    assert priv_follow_data["follow_status"] == "requested"

    # Duplicate pending follow request prevented
    dup_req = client_a.post(
        f"/api/users/{user_c['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert dup_req.status_code == 409

    # Compatibility endpoint blocks unapproved private profile (403) and unauthenticated access (401)
    assert client_a.get(f"/api/users/{user_c['id']}/compatibility").status_code == 403
    assert db_app.test_client().get(f"/api/users/{user_b['id']}/compatibility").status_code == 401

    # Cancel outgoing follow request
    cancel_res = client_a.delete(
        f"/api/users/{user_c['id']}/follow-request",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.get_json()["data"]["request_pending"] is False
    assert cancel_res.get_json()["data"]["follow_status"] == "none"

    # Search excludes private user when query is empty, but allows finding private user by query with hidden compatibility
    search_res = client_a.get("/api/users/search?q=diya")
    assert search_res.status_code == 200
    search_items = search_res.get_json()["data"]["items"]
    assert len(search_items) == 1
    assert search_items[0]["username"] == "diya_k"
    assert search_items[0]["compatibility"]["compatibility_score"] > 0
    assert "Science Fiction" in search_items[0]["compatibility"]["shared_genres"]

    priv_search = client_a.get("/api/users/search?q=hidden_c")
    assert priv_search.status_code == 200
    priv_items = priv_search.get_json()["data"]["items"]
    assert len(priv_items) == 1
    assert priv_items[0]["username"] == "hidden_c"
    assert priv_items[0].get("compatibility") is None

    # Suggestions rank Diya before unfollowed users and exclude private C
    sugg_res = client_a.get("/api/users/suggestions")
    assert sugg_res.status_code == 200
    sugg_items = sugg_res.get_json()["data"]["items"]
    assert any(u["username"] == "diya_k" for u in sugg_items)
    assert all(u["username"] != "hidden_c" for u in sugg_items)

    # Follow Diya
    follow_res = client_a.post(
        f"/api/users/{user_b['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert follow_res.status_code == 201
    assert follow_res.get_json()["data"]["is_following"] is True

    # Duplicate follow prevented
    dup_follow = client_a.post(
        f"/api/users/{user_b['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert dup_follow.status_code == 409

    # Real stats reflected on profile & follower lists
    prof_b = client_a.get(f"/api/users/{user_b['id']}").get_json()["data"]["user"]
    assert prof_b["stats"]["followers_count"] == 1
    assert prof_b["is_following"] is True

    followers_b = client_a.get(f"/api/users/{user_b['id']}/followers").get_json()["data"]
    assert followers_b["total"] == 1
    assert followers_b["items"][0]["username"] == "aarav_m"

    following_a = client_a.get(f"/api/users/{user_a['id']}/following").get_json()["data"]
    assert following_a["total"] == 1
    assert following_a["items"][0]["username"] == "diya_k"

    # Unfollow Diya
    unfollow_res = client_a.delete(
        f"/api/users/{user_b['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert unfollow_res.status_code == 200
    assert unfollow_res.get_json()["data"]["followers_count"] == 0

    # Private follow request: send -> decline -> resend -> accept -> unlocks followers list
    req_again = client_a.post(
        f"/api/users/{user_c['id']}/follow",
        headers={"X-CSRF-Token": csrf_a},
    )
    assert req_again.status_code == 201
    incoming_1 = client_c.get("/api/users/follow-requests/incoming")
    assert incoming_1.status_code == 200
    assert incoming_1.get_json()["data"]["total"] == 1
    assert incoming_1.get_json()["data"]["items"][0]["username"] == "aarav_m"

    decline_res = client_c.post(
        f"/api/users/follow-requests/{user_a['id']}/decline",
        headers={"X-CSRF-Token": csrf_c},
    )
    assert decline_res.status_code == 200
    assert decline_res.get_json()["data"]["declined"] is True
    assert client_c.get("/api/users/follow-requests/incoming").get_json()["data"]["total"] == 0

    assert (
        client_a.post(
            f"/api/users/{user_c['id']}/follow",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 201
    )
    accept_res = client_c.post(
        f"/api/users/follow-requests/{user_a['id']}/accept",
        headers={"X-CSRF-Token": csrf_c},
    )
    assert accept_res.status_code == 200
    assert accept_res.get_json()["data"]["accepted"] is True
    assert accept_res.get_json()["data"]["followers_count"] == 1

    # Approved follower can view private user's stats and followers list
    prof_c = client_a.get(f"/api/users/{user_c['id']}").get_json()["data"]["user"]
    assert prof_c["is_following"] is True
    assert prof_c["follow_status"] == "following"
    assert prof_c["stats"]["followers_count"] == 1
    followers_c = client_a.get(f"/api/users/{user_c['id']}/followers")
    assert followers_c.status_code == 200
    assert followers_c.get_json()["data"]["total"] == 1

    # Switching private -> public auto-accepts pending requests
    assert (
        client_b.post(
            f"/api/users/{user_c['id']}/follow",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 201
    )
    assert (
        client_c.patch(
            "/api/users/privacy",
            json={"profile_visibility": "public"},
            headers={"X-CSRF-Token": csrf_c},
        ).status_code
        == 200
    )
    assert client_c.get("/api/users/follow-requests/incoming").get_json()["data"]["total"] == 0
    prof_c_after_pub = client_b.get(f"/api/users/{user_c['id']}").get_json()["data"]["user"]
    assert prof_c_after_pub["is_following"] is True
    assert prof_c_after_pub["stats"]["followers_count"] == 2

    # Switching public -> private preserves existing approved followers
    assert (
        client_c.patch(
            "/api/users/privacy",
            json={"profile_visibility": "private"},
            headers={"X-CSRF-Token": csrf_c},
        ).status_code
        == 200
    )
    prof_c_after_priv = client_b.get(f"/api/users/{user_c['id']}").get_json()["data"]["user"]
    assert prof_c_after_priv["is_following"] is True
    assert prof_c_after_priv["stats"]["followers_count"] == 2


def test_follow_request_notifications_authz_and_concurrency(db_app, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app.extensions import mongo
    from app.models import create_follow_request_record

    client_a = db_app.test_client()
    client_b = db_app.test_client()
    client_c = db_app.test_client()

    user_a, csrf_a = _login_user(
        client_a, monkeypatch, sub="fr-a", email="fra@example.com", name="Req A", username="req_a"
    )
    user_b, csrf_b = _login_user(
        client_b, monkeypatch, sub="fr-b", email="frb@example.com", name="Req B", username="req_b"
    )
    user_c, csrf_c = _login_user(
        client_c, monkeypatch, sub="fr-c", email="frc@example.com", name="Priv C", username="priv_c"
    )

    assert (
        client_c.patch(
            "/api/users/privacy",
            json={"profile_visibility": "private"},
            headers={"X-CSRF-Token": csrf_c},
        ).status_code
        == 200
    )

    # Send follow request A -> C and verify notification
    assert (
        client_a.post(
            f"/api/users/{user_c['id']}/follow",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 201
    )
    notif_c = client_c.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "follow_request" for n in notif_c)

    # Third party B cannot accept or decline A's request to C
    assert (
        client_b.post(
            f"/api/users/follow-requests/{user_a['id']}/accept",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 404
    )
    assert (
        client_b.post(
            f"/api/users/follow-requests/{user_a['id']}/decline",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 404
    )

    # C accepts A's request and A receives follow_request_accepted notification
    assert (
        client_c.post(
            f"/api/users/follow-requests/{user_a['id']}/accept",
            headers={"X-CSRF-Token": csrf_c},
        ).status_code
        == 200
    )
    notif_a = client_a.get("/api/notifications").get_json()["data"]["items"]
    assert any(n["notification_type"] == "follow_request_accepted" for n in notif_a)

    # Concurrent follow requests B -> C only persist a single request document
    with db_app.app_context():
        def _send():
            try:
                return create_follow_request_record(user_b["id"], user_c["id"])
            except Exception as exc:
                return type(exc).__name__

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: _send(), range(4)))
        assert sum(1 for o in outcomes if isinstance(o, dict)) == 1
        count = mongo.get_db()["follow_requests"].count_documents({})
        assert count == 1


def test_user_blocking_enforced_across_social_and_messaging(db_app, monkeypatch):
    client_a = db_app.test_client()
    client_b = db_app.test_client()

    user_a, csrf_a = _login_user(
        client_a, monkeypatch, sub="blk-a", email="blka@example.com", name="Blocker A", username="blocker_a"
    )
    user_b, csrf_b = _login_user(
        client_b, monkeypatch, sub="blk-b", email="blkb@example.com", name="Blocked B", username="blocked_b"
    )

    # Self-block rejected
    assert (
        client_a.post(f"/api/users/{user_a['id']}/block", headers={"X-CSRF-Token": csrf_a}).status_code
        == 400
    )

    # Follow each other first
    assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 201
    assert client_b.post(f"/api/users/{user_a['id']}/follow", headers={"X-CSRF-Token": csrf_b}).status_code == 201

    # A blocks B
    blk = client_a.post(f"/api/users/{user_b['id']}/block", headers={"X-CSRF-Token": csrf_a})
    assert blk.status_code == 200
    assert blk.get_json()["data"]["blocked"] is True

    # Listed in A's blocked users
    blocks_list = client_a.get("/api/users/blocks").get_json()["data"]["items"]
    assert [u["id"] for u in blocks_list] == [user_b["id"]]

    # Profile access blocked in both directions without leaking details (404)
    assert client_a.get(f"/api/users/{user_b['id']}").status_code == 404
    assert client_b.get(f"/api/users/{user_a['id']}").status_code == 404

    # Search & suggestions exclude blocked user in both directions
    assert client_a.get("/api/users/search?q=blocked_b").get_json()["data"]["items"] == []
    assert client_b.get("/api/users/search?q=blocker_a").get_json()["data"]["items"] == []
    assert all(u["id"] != user_b["id"] for u in client_a.get("/api/users/suggestions").get_json()["data"]["items"])
    assert all(u["id"] != user_a["id"] for u in client_b.get("/api/users/suggestions").get_json()["data"]["items"])

    # Follow attempts rejected in both directions
    assert client_a.post(f"/api/users/{user_b['id']}/follow", headers={"X-CSRF-Token": csrf_a}).status_code == 403
    assert client_b.post(f"/api/users/{user_a['id']}/follow", headers={"X-CSRF-Token": csrf_b}).status_code == 403

    # Direct messages & group creation with blocked user rejected
    assert (
        client_b.post(
            "/api/chat/conversations/direct",
            json={"target_user_id": user_a["id"]},
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 403
    )
    assert (
        client_a.post(
            "/api/chat/conversations/group",
            json={"group_name": "Blocked Group", "participant_ids": [user_b["id"]]},
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 403
    )

    # Unblock restores profile & search visibility
    unblk = client_a.delete(f"/api/users/{user_b['id']}/block", headers={"X-CSRF-Token": csrf_a})
    assert unblk.status_code == 200
    assert unblk.get_json()["data"]["unblocked"] is True
    assert client_a.get(f"/api/users/{user_b['id']}").status_code == 200
