"""Integration and security tests for Phase A Step A3 routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from pymongo import ASCENDING

from app.extensions import mongo
from app.models import (
    COMMENT_LIKES_COLLECTION,
    REVIEW_COMMENTS_COLLECTION,
    REVIEW_LIKES_COLLECTION,
    REVIEWS_COLLECTION,
    ensure_review_comment_indexes,
    ensure_review_likes_indexes,
)


def _login_user_client(db_app, monkeypatch, *, sub: str, email: str, name: str):
    """Create an isolated authenticated Flask test_client and return (client, csrf_token, user_id)."""
    client = db_app.test_client()
    init_res = client.get("/api/auth/google/init")
    assert init_res.status_code == 200
    init_data = init_res.get_json()["data"]
    state, nonce = init_data["state"], init_data["nonce"]

    monkeypatch.setattr(
        "app.services.google_oauth_service.google_id_token.verify_oauth2_token",
        lambda *a, **kw: {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
            "picture": "",
            "iss": "https://accounts.google.com",
            "aud": "test-google-client-id.apps.googleusercontent.com",
            "exp": (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
            "nonce": nonce,
        },
    )
    login_res = client.post("/api/auth/google", json={"id_token": f"tok-{sub}", "state": state})
    assert login_res.status_code in (200, 201)
    payload = login_res.get_json()["data"]
    return client, payload["csrf_token"], payload["user"]["id"]


def _mock_http_response(status_code: int = 200, json_data: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {}
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


# ---------------------------------------------------------------------------
# PART 1 & 6: Auth, CSRF, Input Validation & Activity Routes
# ---------------------------------------------------------------------------


def test_activity_routes_require_auth_csrf_and_validate_payloads(db_app, db_client, monkeypatch):
    # Unauthenticated requests rejected across activity, review write, and comment write routes
    rid = str(ObjectId())
    cid = str(ObjectId())
    for method, path in [
        ("GET", "/api/activity/movies/550"),
        ("PUT", "/api/activity/movies/550/watched"),
        ("DELETE", "/api/activity/movies/550/watched"),
        ("POST", "/api/activity/movies/550/rewatch"),
        ("PUT", "/api/activity/movies/550/watchlist"),
        ("DELETE", "/api/activity/movies/550/watchlist"),
        ("PUT", "/api/activity/movies/550/like"),
        ("DELETE", "/api/activity/movies/550/like"),
        ("PUT", "/api/activity/movies/550/rating"),
        ("DELETE", "/api/activity/movies/550/rating"),
        ("GET", "/api/activity/history"),
        ("GET", "/api/activity/watchlist"),
        ("POST", "/api/movies/550/reviews"),
        ("PUT", f"/api/reviews/{rid}"),
        ("DELETE", f"/api/reviews/{rid}"),
        ("POST", f"/api/reviews/{rid}/like"),
        ("DELETE", f"/api/reviews/{rid}/like"),
        ("POST", f"/api/reviews/{rid}/comments"),
        ("PUT", f"/api/review-comments/{cid}"),
        ("DELETE", f"/api/review-comments/{cid}"),
        ("POST", f"/api/review-comments/{cid}/like"),
        ("DELETE", f"/api/review-comments/{cid}/like"),
    ]:
        res = db_client.open(path, method=method)
        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"

    client, csrf, uid = _login_user_client(
        db_app, monkeypatch, sub="act-u1", email="act1@example.com", name="Activity One"
    )

    # Missing/wrong CSRF token rejected with 403
    no_csrf = client.put("/api/activity/movies/550/watched")
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    bad_csrf = client.post(
        "/api/movies/550/reviews",
        json={"body": "Great film"},
        headers={"X-CSRF-Token": "wrong-csrf"},
    )
    assert bad_csrf.status_code == 403

    # user_id tampering & NoSQL operator injection rejected
    tampered = client.put(
        "/api/activity/movies/550/watched",
        json={"user_id": str(ObjectId())},
        headers={"X-CSRF-Token": csrf},
    )
    assert tampered.status_code == 400

    nosql_query = client.get("/api/activity/history?$where=1")
    assert nosql_query.status_code == 400

    bad_rating = client.put(
        "/api/activity/movies/550/rating",
        json={"rating": 6.3},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_rating.status_code == 400


def test_activity_routes_transitions_rewatch_and_movie_tv_separation(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "secret-tmdb-token"
    tmdb_calls = []

    def fake_get(url, **kwargs):
        tmdb_calls.append(url)
        if "/tv/" in url:
            return _mock_http_response(200, {"id": 550, "name": "TV 550", "first_air_date": "2021-01-01"})
        return _mock_http_response(200, {"id": 550, "title": "Fight Club", "release_date": "1999-10-15"})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    client, csrf, _ = _login_user_client(
        db_app, monkeypatch, sub="act-u2", email="act2@example.com", name="Activity Two"
    )
    headers = {"X-CSRF-Token": csrf}

    # Initial watched + idempotent repeat
    w1 = client.put("/api/activity/movies/550/watched", headers=headers)
    assert w1.status_code == 200
    assert w1.get_json()["data"]["activity"]["watched"] is True
    assert w1.get_json()["data"]["activity"]["watch_count"] == 1
    first_ts = w1.get_json()["data"]["activity"]["first_watched_at"]

    w2 = client.put("/api/activity/movies/550/watched", headers=headers)
    assert w2.status_code == 200
    assert w2.get_json()["data"]["activity"]["watch_count"] == 1
    assert len(tmdb_calls) == 1

    # Rewatch increments watch_count
    rw = client.post("/api/activity/movies/550/rewatch", headers=headers)
    assert rw.status_code == 200
    assert rw.get_json()["data"]["activity"]["watch_count"] == 2

    # Like & rate independently
    lk = client.put("/api/activity/movies/550/like", headers=headers)
    rt = client.put("/api/activity/movies/550/rating", json={"rating": 8.5}, headers=headers)
    assert lk.get_json()["data"]["activity"]["liked"] is True
    assert rt.get_json()["data"]["activity"]["rating"] == 8.5

    # Remove watched preserves timestamps/count & keeps like/rating
    unw = client.delete("/api/activity/movies/550/watched", headers=headers)
    assert unw.get_json()["data"]["activity"]["watched"] is False
    assert unw.get_json()["data"]["activity"]["watch_count"] == 2
    assert unw.get_json()["data"]["activity"]["first_watched_at"] == first_ts
    assert unw.get_json()["data"]["activity"]["liked"] is True
    assert unw.get_json()["data"]["activity"]["rating"] == 8.5

    # Watchlist add + remove + pagination
    wl_add = client.put("/api/activity/movies/550/watchlist", headers=headers)
    assert wl_add.get_json()["data"]["activity"]["in_watchlist"] is True
    wl_list = client.get("/api/activity/watchlist?media_type=movie&page=1&limit=10")
    assert wl_list.status_code == 200
    assert wl_list.get_json()["data"]["count"] == 1

    wl_del = client.delete("/api/activity/movies/550/watchlist", headers=headers)
    assert wl_del.get_json()["data"]["activity"]["in_watchlist"] is False

    # Same tmdb_id as TV stays isolated
    tv_w = client.put("/api/activity/movies/550/watched?media_type=tv", headers=headers)
    assert tv_w.status_code == 200
    assert tv_w.get_json()["data"]["activity"]["media_type"] == "tv"
    assert tv_w.get_json()["data"]["activity"]["watch_count"] == 1

    tv_get = client.get("/api/activity/movies/550?media_type=tv")
    movie_get = client.get("/api/activity/movies/550?media_type=movie")
    assert tv_get.get_json()["data"]["activity"]["rating"] is None
    assert movie_get.get_json()["data"]["activity"]["rating"] == 8.5

    # History & unlike / remove rating
    history_tv = client.get("/api/activity/history?media_type=tv&limit=5&page=1")
    assert history_tv.get_json()["data"]["count"] == 1
    assert client.delete("/api/activity/movies/550/like", headers=headers).get_json()["data"]["activity"]["liked"] is False
    assert client.delete("/api/activity/movies/550/rating", headers=headers).get_json()["data"]["activity"]["rating"] is None


# ---------------------------------------------------------------------------
# PART 2 & 4: Review Routes, Ownership, Replacement, Privacy & Likes
# ---------------------------------------------------------------------------


def test_review_routes_ownership_replacement_privacy_and_likes(db_app, monkeypatch):
    author_client, author_csrf, author_id = _login_user_client(
        db_app, monkeypatch, sub="rev-author", email="author@example.com", name="Author"
    )
    other_client, other_csrf, _ = _login_user_client(
        db_app, monkeypatch, sub="rev-other", email="other@example.com", name="Other"
    )
    anon_client = db_app.test_client()

    # Create review (must NOT mark movie as watched)
    create_res = author_client.post(
        "/api/movies/27205/reviews",
        json={
            "title": "  <b>Layer</b> Cake ",
            "body": "<b>Mind-bending</b> cinema.",
            "contains_spoilers": True,
        },
        headers={"X-CSRF-Token": author_csrf},
    )
    assert create_res.status_code == 201
    review = create_res.get_json()["data"]["review"]
    review_id = review["id"]
    assert review["title"] == "Layer Cake"
    assert review["body"] == "Mind-bending cinema."
    assert review["contains_spoilers"] is True
    assert author_client.get("/api/activity/movies/27205").get_json()["data"]["activity"]["watched"] is False

    # Cannot tamper with likes_count or duplicate active review
    assert (
        author_client.post(
            "/api/movies/27205/reviews",
            json={"body": "Another one"},
            headers={"X-CSRF-Token": author_csrf},
        ).status_code
        == 409
    )
    assert (
        author_client.put(
            f"/api/reviews/{review_id}",
            json={"likes_count": 999},
            headers={"X-CSRF-Token": author_csrf},
        ).status_code
        == 400
    )

    # Other user cannot update/delete
    assert (
        other_client.put(
            f"/api/reviews/{review_id}",
            json={"body": "Vandalism"},
            headers={"X-CSRF-Token": other_csrf},
        ).status_code
        == 403
    )
    assert other_client.delete(f"/api/reviews/{review_id}", headers={"X-CSRF-Token": other_csrf}).status_code == 403

    # Review likes: unique per user, duplicate-safe, independent from rating, idempotent unlike
    like1 = other_client.post(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": other_csrf})
    like2 = other_client.post(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": other_csrf})
    assert like1.status_code == 200 and like1.get_json()["data"]["likes_count"] == 1
    assert like2.status_code == 200 and like2.get_json()["data"]["likes_count"] == 1
    assert other_client.get("/api/activity/movies/27205").get_json()["data"]["activity"]["rating"] is None

    with db_app.app_context():
        ensure_review_likes_indexes()
        assert mongo.get_db()[REVIEW_LIKES_COLLECTION].count_documents({"review_id": ObjectId(review_id)}) == 1

    unlike1 = other_client.delete(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": other_csrf})
    unlike2 = other_client.delete(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": other_csrf})
    assert unlike1.get_json()["data"]["likes_count"] == 0
    assert unlike2.get_json()["data"]["likes_count"] == 0

    # Privacy enforcement: author hides reviews -> non-owners & anon cannot view, list, like, or comment
    priv_res = author_client.patch(
        "/api/users/privacy",
        json={"show_reviews": False},
        headers={"X-CSRF-Token": author_csrf},
    )
    assert priv_res.status_code == 200

    assert anon_client.get(f"/api/reviews/{review_id}").status_code == 403
    assert other_client.get(f"/api/reviews/{review_id}").status_code == 403
    assert other_client.post(f"/api/reviews/{review_id}/like", headers={"X-CSRF-Token": other_csrf}).status_code == 403
    assert (
        other_client.post(
            f"/api/reviews/{review_id}/comments",
            json={"body": "Blocked comment"},
            headers={"X-CSRF-Token": other_csrf},
        ).status_code
        == 403
    )
    hidden_list = other_client.get("/api/movies/27205/reviews")
    assert hidden_list.status_code == 200
    assert hidden_list.get_json()["data"]["count"] == 0

    # Owner still accesses own private review
    own_list = author_client.get("/api/movies/27205/reviews")
    assert own_list.get_json()["data"]["count"] == 1
    assert author_client.get(f"/api/reviews/{review_id}").status_code == 200

    # Restore public visibility, delete & replace
    author_client.patch("/api/users/privacy", json={"show_reviews": True}, headers={"X-CSRF-Token": author_csrf})
    del_res = author_client.delete(f"/api/reviews/{review_id}", headers={"X-CSRF-Token": author_csrf})
    assert del_res.status_code == 200
    assert del_res.get_json()["data"]["review"]["status"] == "removed"
    assert anon_client.get(f"/api/reviews/{review_id}").status_code == 404

    rep_res = author_client.post(
        "/api/movies/27205/reviews",
        json={"body": "Replacement active review."},
        headers={"X-CSRF-Token": author_csrf},
    )
    assert rep_res.status_code == 201
    assert rep_res.get_json()["data"]["review"]["id"] != review_id


# ---------------------------------------------------------------------------
# PART 3: Review Comments, Replies, Moderation, Nesting, Pagination & Likes
# ---------------------------------------------------------------------------


def test_review_comments_replies_moderation_likes_and_pagination(db_app, monkeypatch):
    rev_owner_client, rev_owner_csrf, rev_owner_id = _login_user_client(
        db_app, monkeypatch, sub="c-rev-owner", email="crev@example.com", name="ReviewOwner"
    )
    commenter_client, commenter_csrf, commenter_id = _login_user_client(
        db_app, monkeypatch, sub="c-commenter", email="ccom@example.com", name="Commenter"
    )
    bystander_client, bystander_csrf, _ = _login_user_client(
        db_app, monkeypatch, sub="c-bystander", email="cbys@example.com", name="Bystander"
    )

    rev_res = rev_owner_client.post(
        "/api/movies/603/reviews",
        json={"body": "Sci-fi classic."},
        headers={"X-CSRF-Token": rev_owner_csrf},
    )
    review_id = rev_res.get_json()["data"]["review"]["id"]

    # Commenter posts top-level comment (must NOT mark watched or create review)
    c1_res = commenter_client.post(
        f"/api/reviews/{review_id}/comments",
        json={"body": "  <b>Totally</b> agree!  "},
        headers={"X-CSRF-Token": commenter_csrf},
    )
    assert c1_res.status_code == 201
    c1 = c1_res.get_json()["data"]["comment"]
    assert c1["body"] == "Totally agree!"
    assert c1["parent_comment_id"] is None
    assert commenter_client.get("/api/activity/movies/603").get_json()["data"]["activity"]["watched"] is False

    # Review owner replies to c1
    r1_res = rev_owner_client.post(
        f"/api/reviews/{review_id}/comments",
        json={"body": "Thanks!", "parent_comment_id": c1["id"]},
        headers={"X-CSRF-Token": rev_owner_csrf},
    )
    assert r1_res.status_code == 201
    r1 = r1_res.get_json()["data"]["comment"]
    assert r1["parent_comment_id"] == c1["id"]

    # Replying to a reply (invalid nesting > 1 level) is rejected
    bad_nest = commenter_client.post(
        f"/api/reviews/{review_id}/comments",
        json={"body": "Too deep", "parent_comment_id": r1["id"]},
        headers={"X-CSRF-Token": commenter_csrf},
    )
    assert bad_nest.status_code == 400

    # User_id or likes_count injection blocked
    assert (
        commenter_client.post(
            f"/api/reviews/{review_id}/comments",
            json={"body": "Bad", "likes_count": 10},
            headers={"X-CSRF-Token": commenter_csrf},
        ).status_code
        == 400
    )

    # Comment author can edit own comment; review owner & bystander CANNOT edit another user's comment
    assert (
        rev_owner_client.put(
            f"/api/review-comments/{c1['id']}",
            json={"body": "Rewritten by review owner"},
            headers={"X-CSRF-Token": rev_owner_csrf},
        ).status_code
        == 403
    )
    edit_res = commenter_client.put(
        f"/api/review-comments/{c1['id']}",
        json={"body": "Updated thoughtful comment."},
        headers={"X-CSRF-Token": commenter_csrf},
    )
    assert edit_res.status_code == 200
    assert edit_res.get_json()["data"]["comment"]["body"] == "Updated thoughtful comment."

    # Comment likes: duplicate-safe & idempotent unlike
    cl1 = bystander_client.post(f"/api/review-comments/{c1['id']}/like", headers={"X-CSRF-Token": bystander_csrf})
    cl2 = bystander_client.post(f"/api/review-comments/{c1['id']}/like", headers={"X-CSRF-Token": bystander_csrf})
    assert cl1.status_code == 200 and cl1.get_json()["data"]["likes_count"] == 1
    assert cl2.status_code == 200 and cl2.get_json()["data"]["likes_count"] == 1
    with db_app.app_context():
        ensure_review_comment_indexes()
        assert mongo.get_db()[COMMENT_LIKES_COLLECTION].count_documents({"comment_id": ObjectId(c1["id"])}) == 1
        c_idx = mongo.get_db()[REVIEW_COMMENTS_COLLECTION].index_information()
        assert "idx_review_comments_review_parent_created" in c_idx
        cl_idx = mongo.get_db()[COMMENT_LIKES_COLLECTION].index_information()
        assert list(cl_idx["uq_comment_likes_user_comment"]["key"]) == [
            ("user_id", ASCENDING),
            ("comment_id", ASCENDING),
        ]
        assert cl_idx["uq_comment_likes_user_comment"].get("unique") is True

    assert bystander_client.delete(
        f"/api/review-comments/{c1['id']}/like", headers={"X-CSRF-Token": bystander_csrf}
    ).get_json()["data"]["likes_count"] == 0

    # Add 2 more top-level comments to verify pagination
    c2 = bystander_client.post(
        f"/api/reviews/{review_id}/comments",
        json={"body": "Second top-level comment"},
        headers={"X-CSRF-Token": bystander_csrf},
    ).get_json()["data"]["comment"]
    c3 = commenter_client.post(
        f"/api/reviews/{review_id}/comments",
        json={"body": "Third top-level comment"},
        headers={"X-CSRF-Token": commenter_csrf},
    ).get_json()["data"]["comment"]

    page1 = bystander_client.get(f"/api/reviews/{review_id}/comments?page=1&limit=2")
    page2 = bystander_client.get(f"/api/reviews/{review_id}/comments?page=2&limit=2")
    p1_data = page1.get_json()["data"]
    p2_data = page2.get_json()["data"]
    assert p1_data["count"] == 2
    assert p1_data["top_level_comments"] == 3
    assert p1_data["total_comments"] == 4
    assert p1_data["items"][0]["replies_count"] == 1
    assert p2_data["count"] == 1
    assert p2_data["items"][0]["id"] == c3["id"]

    # Bystander cannot delete another user's comment
    assert (
        bystander_client.delete(
            f"/api/review-comments/{c1['id']}", headers={"X-CSRF-Token": bystander_csrf}
        ).status_code
        == 403
    )

    # Review owner moderates (deletes) c1 -> c1 and its child reply r1 are soft-removed
    mod_del = rev_owner_client.delete(
        f"/api/review-comments/{c1['id']}", headers={"X-CSRF-Token": rev_owner_csrf}
    )
    assert mod_del.status_code == 200
    assert mod_del.get_json()["data"]["comment"]["moderated_by_review_owner"] is True

    after_mod = bystander_client.get(f"/api/reviews/{review_id}/comments").get_json()["data"]
    assert after_mod["top_level_comments"] == 2
    assert after_mod["total_comments"] == 2

    # Posting comments onto a removed review fails cleanly
    rev_owner_client.delete(f"/api/reviews/{review_id}", headers={"X-CSRF-Token": rev_owner_csrf})
    assert (
        commenter_client.post(
            f"/api/reviews/{review_id}/comments",
            json={"body": "On removed review"},
            headers={"X-CSRF-Token": commenter_csrf},
        ).status_code
        == 404
    )
    assert bystander_client.get(f"/api/reviews/{review_id}/comments").status_code == 404


# ---------------------------------------------------------------------------
# PART 5 & 7: Watch Provider Routes, Rate Limiting & DB Failure Handling
# ---------------------------------------------------------------------------


def test_watch_provider_routes_country_categories_and_empty_state(db_app, db_client, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"

    def fake_get(url, **kwargs):
        if "/tv/" in url:
            return _mock_http_response(200, {"id": 1399, "results": {}})
        return _mock_http_response(
            200,
            {
                "id": 550,
                "results": {
                    "IN": {
                        "link": "https://www.themoviedb.org/movie/550/watch?locale=IN",
                        "flatrate": [{"provider_id": 122, "provider_name": "Hotstar", "logo_path": "/hs.jpg"}],
                        "ads": [{"provider_id": 501, "provider_name": "MiniTV", "logo_path": "/mt.jpg"}],
                    }
                },
            },
        )

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    in_res = db_client.get("/api/movies/550/watch-providers?country=IN")
    assert in_res.status_code == 200
    in_data = in_res.get_json()["data"]
    assert in_data["country"] == "IN"
    assert in_data["available"] is True
    # TMDB intermediary watch-page link is never returned as destination_url
    assert in_data["tmdb_link"] is None
    assert in_data["providers"]["subscription"][0]["provider_name"] == "Hotstar"
    assert in_data["providers"]["free_with_ads"][0]["provider_name"] == "MiniTV"
    assert in_data["providers"]["subscription"][0]["destination_url"] is None
    assert in_data["sources_used"] == ["tmdb"]
    assert in_data["region"] == "IN"
    assert len(in_data["results"]["flatrate"]) == 1

    tv_empty = db_client.get("/api/tv/1399/watch-providers?country=US")
    assert tv_empty.status_code == 200
    assert tv_empty.get_json()["data"]["available"] is False
    assert tv_empty.get_json()["data"]["providers"]["rent"] == []

    assert db_client.get("/api/movies/550/watch-providers?country=INVALID").status_code == 400


def test_phase_a_routes_rate_limiting_and_database_errors(db_app, monkeypatch):
    client, csrf, _ = _login_user_client(
        db_app, monkeypatch, sub="rl-user", email="rl@example.com", name="RL User"
    )
    headers = {"X-CSRF-Token": csrf}

    # Activity rate limiting
    db_app.config["ACTIVITY_RATE_LIMIT_MAX"] = 2
    db_app.config["ACTIVITY_RATE_LIMIT_WINDOW_SECONDS"] = 60
    assert client.get("/api/activity/movies/550").status_code == 200
    assert client.get("/api/activity/movies/551").status_code == 200
    act_limited = client.get("/api/activity/movies/552")
    assert act_limited.status_code == 429
    assert act_limited.get_json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "Retry-After" in act_limited.headers

    # Reviews/comments rate limiting
    db_app.config["REVIEWS_RATE_LIMIT_MAX"] = 2
    assert client.get("/api/movies/550/reviews").status_code == 200
    assert client.get("/api/movies/551/reviews").status_code == 200
    rev_limited = client.get("/api/movies/552/reviews")
    assert rev_limited.status_code == 429
    assert "Retry-After" in rev_limited.headers

    # Simulated database failure surfaces safe 503 JSON without leaking secrets/stack trace
    db_app.config["ACTIVITY_RATE_LIMIT_MAX"] = 50
    db_app.config["REVIEWS_RATE_LIMIT_MAX"] = 50
    from app.utils.errors import DatabaseConnectionError

    monkeypatch.setattr(
        "app.services.activity_service.get_user_movie_state",
        MagicMock(side_effect=DatabaseConnectionError("Database connection is unavailable.")),
    )
    db_err = client.put("/api/activity/movies/550/watched", headers=headers)
    assert db_err.status_code == 503
    assert db_err.get_json()["error"]["code"] == "DATABASE_UNAVAILABLE"
