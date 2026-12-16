"""Automated tests for Phase A Step A1 activity tracking validators and models."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.extensions import mongo
from app.models import (
    ACTIVITY_EVENTS_COLLECTION,
    REVIEWS_COLLECTION,
    USER_MOVIE_STATES_COLLECTION,
    create_review,
    delete_user_movie_state,
    ensure_activity_event_indexes,
    ensure_review_indexes,
    ensure_user_movie_state_indexes,
    get_active_user_review,
    get_review_by_id,
    get_user_movie_state,
    list_activity_events,
    list_reviews,
    list_user_movie_states,
    record_activity_event,
    remove_review,
    update_review,
    upsert_user_movie_state,
)
from app.utils.errors import (
    ConflictError,
    DatabaseConnectionError,
    NotFoundError,
    ValidationError,
)
from app.utils.validators import (
    MAX_REVIEW_BODY_LENGTH,
    MAX_REVIEW_TITLE_LENGTH,
    SUPPORTED_ACTIVITY_EVENT_TYPES,
    validate_activity_event_type,
    validate_media_type,
    validate_movie_snapshot,
    validate_rating,
    validate_review_body,
    validate_review_title,
)


# ---------------------------------------------------------------------------
# Validator tests
# ---------------------------------------------------------------------------


def test_validate_media_type():
    assert validate_media_type("movie") == "movie"
    assert validate_media_type(" TV ") == "tv"
    assert validate_media_type(None, default="movie") == "movie"

    for bad_value in [None, "", "anime", 123]:
        with pytest.raises(ValidationError):
            validate_media_type(bad_value)


def test_validate_rating():
    assert validate_rating(0.5) == 0.5
    assert validate_rating(7) == 7.0
    assert validate_rating(8.5) == 8.5
    assert validate_rating(10.0) == 10.0
    assert validate_rating(None, allow_none=True) is None

    for bad_rating in [None, "8.5", 0, 0.25, 4.3, 10.5, -1, True, False, float("nan"), float("inf"), "abc"]:
        with pytest.raises(ValidationError):
            validate_rating(bad_rating)


def test_validate_review_title_and_body():
    assert validate_review_title(None) == ""
    assert validate_review_title("  <b>Great</b> Film  ") == "Great Film"
    assert validate_review_title("x" * MAX_REVIEW_TITLE_LENGTH) == "x" * MAX_REVIEW_TITLE_LENGTH

    with pytest.raises(ValidationError):
        validate_review_title("", required=True)
    with pytest.raises(ValidationError):
        validate_review_title("x" * (MAX_REVIEW_TITLE_LENGTH + 1))

    sanitized_body = validate_review_body("  <b>Loved</b> the <img src=x onerror=alert(1)>cinematography.  ")
    assert "<" not in sanitized_body and ">" not in sanitized_body
    assert sanitized_body == "Loved the cinematography."
    assert validate_review_body("a" * MAX_REVIEW_BODY_LENGTH) == "a" * MAX_REVIEW_BODY_LENGTH

    for bad_body in [None, "", "   ", "<script></script>", "a" * (MAX_REVIEW_BODY_LENGTH + 1)]:
        with pytest.raises(ValidationError):
            validate_review_body(bad_body)


def test_validate_activity_event_type():
    for event_type in SUPPORTED_ACTIVITY_EVENT_TYPES:
        assert validate_activity_event_type(event_type.upper()) == event_type

    for bad_event in [None, "", "deleted", "clicked", 42]:
        with pytest.raises(ValidationError):
            validate_activity_event_type(bad_event)


def test_validate_movie_snapshot():
    snapshot = validate_movie_snapshot(
        {
            "title": "  <i>Inception</i> ",
            "release_year": 2010,
            "poster_path": "/poster.jpg",
            "genre_ids": [28, 878, 28],
        }
    )
    assert snapshot == {
        "title": "Inception",
        "release_year": 2010,
        "poster_path": "/poster.jpg",
        "genre_ids": [28, 878],
    }

    with pytest.raises(ValidationError):
        validate_movie_snapshot({"$set": {"title": "bad"}})
    with pytest.raises(ValidationError):
        validate_movie_snapshot({"unknown_key": "nope"})
    with pytest.raises(ValidationError):
        validate_movie_snapshot({"genre_ids": ["bad"]})


# ---------------------------------------------------------------------------
# UserMovieState model tests
# ---------------------------------------------------------------------------


def test_user_movie_state_indexes_and_uniqueness(db_app):
    with db_app.app_context():
        ensure_user_movie_state_indexes()
        # Idempotent second call
        ensure_user_movie_state_indexes()

        db = mongo.get_db()
        indexes = db[USER_MOVIE_STATES_COLLECTION].index_information()
        assert list(indexes["uq_user_movie_state_item"]["key"]) == [
            ("user_id", ASCENDING),
            ("media_type", ASCENDING),
            ("tmdb_id", ASCENDING),
        ]
        assert indexes["uq_user_movie_state_item"].get("unique") is True
        assert list(indexes["idx_user_movie_state_watched"]["key"]) == [
            ("user_id", ASCENDING),
            ("watched", ASCENDING),
            ("last_watched_at", DESCENDING),
        ]
        assert list(indexes["idx_user_movie_state_watchlist"]["key"]) == [
            ("user_id", ASCENDING),
            ("in_watchlist", ASCENDING),
            ("watchlist_added_at", DESCENDING),
        ]
        assert list(indexes["idx_user_movie_state_liked"]["key"]) == [
            ("user_id", ASCENDING),
            ("liked", ASCENDING),
            ("liked_at", DESCENDING),
        ]
        assert list(indexes["idx_user_movie_state_media_rating"]["key"]) == [
            ("tmdb_id", ASCENDING),
            ("media_type", ASCENDING),
            ("rating", ASCENDING),
        ]

        uid = ObjectId()
        now = datetime.now(timezone.utc)
        db[USER_MOVIE_STATES_COLLECTION].insert_one(
            {
                "user_id": uid,
                "media_type": "movie",
                "tmdb_id": 27205,
                "created_at": now,
                "updated_at": now,
            }
        )
        with pytest.raises(DuplicateKeyError):
            db[USER_MOVIE_STATES_COLLECTION].insert_one(
                {
                    "user_id": uid,
                    "media_type": "movie",
                    "tmdb_id": 27205,
                    "created_at": now,
                    "updated_at": now,
                }
            )


def test_user_movie_state_crud_and_media_separation(db_app):
    with db_app.app_context():
        uid = ObjectId()
        now = datetime.now(timezone.utc)

        # Initial upsert initializes all expected default fields
        movie_state = upsert_user_movie_state(
            str(uid),
            550,
            "movie",
            updates={
                "watched": True,
                "watch_count": 1,
                "first_watched_at": now,
                "last_watched_at": now,
                "rating": 9.0,
                "rated_at": now,
            },
            movie_snapshot={
                "title": "Fight Club",
                "release_year": 1999,
                "poster_path": "/fc.jpg",
                "genre_ids": [18],
            },
        )
        assert movie_state["user_id"] == str(uid)
        raw_doc = mongo.get_db()[USER_MOVIE_STATES_COLLECTION].find_one(
            {"user_id": uid, "media_type": "movie", "tmdb_id": 550}
        )
        assert raw_doc is not None and isinstance(raw_doc["user_id"], ObjectId)
        assert movie_state["tmdb_id"] == 550
        assert movie_state["media_type"] == "movie"
        assert movie_state["watched"] is True
        assert movie_state["watch_count"] == 1
        assert movie_state["in_watchlist"] is False
        assert movie_state["watchlist_added_at"] is None
        assert movie_state["liked"] is False
        assert movie_state["liked_at"] is None
        assert movie_state["rating"] == 9.0
        assert movie_state["movie_snapshot"]["title"] == "Fight Club"

        # Same tmdb_id as TV remains strictly separate
        tv_state = upsert_user_movie_state(
            uid,
            550,
            "tv",
            updates={
                "in_watchlist": True,
                "watchlist_added_at": now,
                "liked": True,
                "liked_at": now,
            },
        )
        assert tv_state["id"] != movie_state["id"]
        assert tv_state["media_type"] == "tv"
        assert tv_state["watched"] is False
        assert tv_state["in_watchlist"] is True
        assert tv_state["rating"] is None

        fetched_movie = get_user_movie_state(uid, 550, "movie")
        assert fetched_movie is not None and fetched_movie["rating"] == 9.0

        # Filtering
        assert len(list_user_movie_states(uid, watched=True)) == 1
        assert len(list_user_movie_states(uid, in_watchlist=True, media_type="tv")) == 1
        assert len(list_user_movie_states(uid, liked=True)) == 1

        # Clear rating back to None
        updated_movie = upsert_user_movie_state(uid, 550, "movie", updates={"rating": None, "rated_at": None})
        assert updated_movie["rating"] is None

        # Delete movie only, TV remains
        assert delete_user_movie_state(uid, 550, "movie") is True
        assert delete_user_movie_state(uid, 550, "movie") is False
        assert get_user_movie_state(uid, 550, "movie") is None
        assert get_user_movie_state(uid, 550, "tv") is not None


def test_user_movie_state_invalid_inputs_and_db_errors(db_app):
    with db_app.app_context():
        uid = ObjectId()
        with pytest.raises(ValidationError):
            get_user_movie_state("not-an-objectid", 10, "movie")
        with pytest.raises(ValidationError):
            upsert_user_movie_state(uid, -5, "movie")
        with pytest.raises(ValidationError):
            upsert_user_movie_state(uid, 10, "podcast")
        with pytest.raises(ValidationError):
            upsert_user_movie_state(uid, 10, "movie", updates={"rating": 4.2})
        with pytest.raises(ValidationError):
            upsert_user_movie_state(uid, 10, "movie", updates={"unknown": 1})

        failing_db = MagicMock()
        failing_db.__getitem__.return_value.create_indexes.side_effect = PyMongoError("atlas down")
        with pytest.raises(DatabaseConnectionError):
            ensure_user_movie_state_indexes(db=failing_db)

        failing_db.__getitem__.return_value.find_one.side_effect = PyMongoError("read failed")
        with pytest.raises(DatabaseConnectionError):
            get_user_movie_state(uid, 10, "movie", db=failing_db)


# ---------------------------------------------------------------------------
# Review model tests
# ---------------------------------------------------------------------------


def test_review_indexes(db_app):
    with db_app.app_context():
        ensure_review_indexes()
        ensure_review_indexes()

        indexes = mongo.get_db()[REVIEWS_COLLECTION].index_information()
        assert list(indexes["idx_reviews_user_media_status"]["key"]) == [
            ("user_id", ASCENDING),
            ("media_type", ASCENDING),
            ("tmdb_id", ASCENDING),
            ("status", ASCENDING),
        ]
        assert list(indexes["idx_reviews_media_created"]["key"]) == [
            ("tmdb_id", ASCENDING),
            ("media_type", ASCENDING),
            ("created_at", DESCENDING),
        ]
        assert list(indexes["idx_reviews_user_created"]["key"]) == [
            ("user_id", ASCENDING),
            ("created_at", DESCENDING),
        ]
        assert list(indexes["uq_reviews_active_lock"]["key"]) == [("active_lock_key", ASCENDING)]
        assert indexes["uq_reviews_active_lock"].get("unique") is True
        assert indexes["uq_reviews_active_lock"].get("sparse") is True


def test_review_lifecycle_uniqueness_removal_and_replacement(db_app):
    with db_app.app_context():
        uid = ObjectId()

        first = create_review(
            user_id=uid,
            tmdb_id=157336,
            media_type="movie",
            title="  <b>Mind-bending</b> ",
            body="<b>Worth</b> every minute on IMAX.",
            contains_spoilers=False,
        )
        assert first["status"] == "active"
        assert first["likes_count"] == 0
        assert first["title"] == "Mind-bending"
        assert first["body"] == "Worth every minute on IMAX."

        # Duplicate active review for same (user, media_type, tmdb_id) is blocked
        with pytest.raises(ConflictError) as exc_info:
            create_review(
                user_id=uid,
                tmdb_id=157336,
                media_type="movie",
                title="Second try",
                body="Should conflict.",
            )
        assert exc_info.value.code == "DUPLICATE_ACTIVE_REVIEW"

        # Same tmdb_id as TV is allowed concurrently
        tv_review = create_review(
            user_id=uid,
            tmdb_id=157336,
            media_type="tv",
            title="TV entry",
            body="Separate TV review.",
        )
        assert tv_review["media_type"] == "tv"

        # Update active review
        edited = update_review(
            first["id"],
            title="Still Brilliant",
            body="Rewatch confirmed it.",
            contains_spoilers=True,
        )
        assert edited["title"] == "Still Brilliant"
        assert edited["body"] == "Rewatch confirmed it."
        assert edited["contains_spoilers"] is True

        # Soft-remove allows creating a replacement review without deleting history
        removed = remove_review(first["id"])
        assert removed["status"] == "removed"
        assert get_review_by_id(first["id"]) is None
        assert get_review_by_id(first["id"], include_removed=True) is not None
        assert get_active_user_review(uid, 157336, "movie") is None

        with pytest.raises(NotFoundError):
            update_review(first["id"], body="Cannot edit removed review.")
        with pytest.raises(NotFoundError):
            remove_review(first["id"])

        replacement = create_review(
            user_id=uid,
            tmdb_id=157336,
            media_type="movie",
            title="Replacement",
            body="Fresh perspective after rewatch.",
        )
        assert replacement["id"] != first["id"]
        assert replacement["status"] == "active"

        active_for_movie = list_reviews(tmdb_id=157336, media_type="movie")
        all_for_movie = list_reviews(tmdb_id=157336, media_type="movie", include_removed=True)
        assert len(active_for_movie) == 1
        assert len(all_for_movie) == 2


def test_review_invalid_inputs_and_db_errors(db_app):
    with db_app.app_context():
        uid = ObjectId()
        with pytest.raises(ValidationError):
            create_review(user_id="bad", tmdb_id=10, media_type="movie", body="Nice")
        with pytest.raises(ValidationError):
            create_review(user_id=uid, tmdb_id=0, media_type="movie", body="Nice")
        with pytest.raises(ValidationError):
            create_review(user_id=uid, tmdb_id=10, media_type="movie", body="   ")
        with pytest.raises(ValidationError):
            get_review_by_id("not-valid-oid")

        failing_db = MagicMock()
        failing_db.__getitem__.return_value.find_one.return_value = None
        failing_db.__getitem__.return_value.insert_one.side_effect = PyMongoError("write error")
        with pytest.raises(DatabaseConnectionError):
            create_review(user_id=uid, tmdb_id=10, media_type="movie", body="Valid", db=failing_db)


# ---------------------------------------------------------------------------
# ActivityEvent model tests
# ---------------------------------------------------------------------------


def test_activity_event_indexes_and_recording(db_app):
    with db_app.app_context():
        ensure_activity_event_indexes()
        ensure_activity_event_indexes()

        indexes = mongo.get_db()[ACTIVITY_EVENTS_COLLECTION].index_information()
        assert list(indexes["idx_activity_events_user_occurred"]["key"]) == [
            ("user_id", ASCENDING),
            ("occurred_at", DESCENDING),
        ]
        assert list(indexes["idx_activity_events_user_type_occurred"]["key"]) == [
            ("user_id", ASCENDING),
            ("event_type", ASCENDING),
            ("occurred_at", DESCENDING),
        ]
        assert list(indexes["idx_activity_events_media_occurred"]["key"]) == [
            ("tmdb_id", ASCENDING),
            ("media_type", ASCENDING),
            ("occurred_at", DESCENDING),
        ]

        uid = ObjectId()
        base_time = datetime.now(timezone.utc)
        ordered_types = sorted(SUPPORTED_ACTIVITY_EVENT_TYPES)
        for idx, event_type in enumerate(ordered_types):
            event = record_activity_event(
                user_id=uid,
                tmdb_id=603,
                media_type="movie" if idx % 2 == 0 else "tv",
                event_type=event_type,
                value={"rating": 8.5} if event_type == "rated" else None,
                occurred_at=base_time + timedelta(seconds=idx),
            )
            assert event["event_type"] == event_type
            assert event["occurred_at"].tzinfo is not None

        all_events = list_activity_events(uid)
        assert len(all_events) == len(ordered_types)
        # Sorted descending by occurred_at
        assert all_events[0]["event_type"] == ordered_types[-1]

        rated_events = list_activity_events(uid, event_type="rated")
        assert len(rated_events) == 1
        assert rated_events[0]["value"] == {"rating": 8.5}

        tv_events = list_activity_events(uid, media_type="tv")
        assert all(ev["media_type"] == "tv" for ev in tv_events)


def test_activity_event_invalid_inputs_and_db_errors(db_app):
    with db_app.app_context():
        uid = ObjectId()
        with pytest.raises(ValidationError):
            record_activity_event(user_id="bad-id", tmdb_id=603, event_type="watched")
        with pytest.raises(ValidationError):
            record_activity_event(user_id=uid, tmdb_id=0, event_type="watched")
        with pytest.raises(ValidationError):
            record_activity_event(user_id=uid, tmdb_id=603, event_type="invalid_event")
        with pytest.raises(ValidationError):
            record_activity_event(
                user_id=uid,
                tmdb_id=603,
                event_type="rated",
                value={"$where": "this.x"},
            )

        failing_db = MagicMock()
        failing_db.__getitem__.return_value.insert_one.side_effect = PyMongoError("insert error")
        with pytest.raises(DatabaseConnectionError):
            record_activity_event(user_id=uid, tmdb_id=603, event_type="watched", db=failing_db)
