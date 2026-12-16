"""Tests for Phase 3, Step 3.1: Persistent movie and TV feature extraction."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
import requests

from app.extensions import mongo
from app.models import MOVIE_CACHE_COLLECTION, MOVIE_FEATURES_COLLECTION, get_movie_feature
from app.models.user_model import utc_now
from app.services import movie_feature_service
from app.utils.errors import AppError, NotFoundError, ValidationError


def _mock_resp(status_code: int = 200, json_data: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {}
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def test_movie_and_tv_feature_extraction_persistence_and_cache_reuse(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    http_calls = []

    def fake_get(url, headers=None, params=None, timeout=None, verify=None):
        http_calls.append({"url": url, "params": params})
        if url.endswith("/movie/27205"):
            return _mock_resp(
                200,
                {
                    "id": 27205,
                    "title": "Inception",
                    "original_title": "Inception",
                    "overview": "A thief who steals corporate secrets through dream-sharing technology.",
                    "tagline": "Your mind is the scene of the crime.",
                    "poster_path": "/inception.jpg",
                    "backdrop_path": "/inception_bg.jpg",
                    "release_date": "2010-07-16",
                    "runtime": 148,
                    "original_language": "en",
                    "spoken_languages": [{"iso_639_1": "en"}, {"iso_639_1": "ja"}],
                    "origin_country": ["US", "GB"],
                    "popularity": 120.5,
                    "vote_average": 8.4,
                    "vote_count": 35000,
                    "genres": [
                        {"id": 28, "name": "Action"},
                        {"id": 878, "name": "Science Fiction"},
                        {"id": 53, "name": "Thriller"},
                    ],
                    "keywords": {
                        "keywords": [
                            {"id": 1, "name": "heist"},
                            {"id": 2, "name": "psychological"},
                            {"id": 3, "name": "twist ending"},
                        ]
                    },
                    "credits": {
                        "cast": [
                            {"id": 6193, "name": "Leonardo DiCaprio", "character": "Cobb", "order": 0},
                            {"id": 24045, "name": "Joseph Gordon-Levitt", "character": "Arthur", "order": 1},
                        ],
                        "crew": [
                            {"id": 525, "name": "Christopher Nolan", "job": "Director", "department": "Directing"},
                            {"id": 947, "name": "Hans Zimmer", "job": "Original Music Composer", "department": "Sound"},
                        ],
                    },
                },
            )
        if url.endswith("/tv/27205"):
            return _mock_resp(
                200,
                {
                    "id": 27205,
                    "name": "Dark",
                    "original_name": "Dark",
                    "overview": "A missing child sets four families on a frantic hunt for answers.",
                    "first_air_date": "2017-12-01",
                    "episode_run_time": [53],
                    "original_language": "de",
                    "origin_country": ["DE"],
                    "genres": [
                        {"id": 18, "name": "Drama"},
                        {"id": 9648, "name": "Mystery"},
                    ],
                    "keywords": {
                        "results": [
                            {"id": 10, "name": "time travel"},
                            {"id": 11, "name": "non linear"},
                        ]
                    },
                    "created_by": [{"id": 1001, "name": "Baran bo Odar"}],
                    "credits": {
                        "cast": [{"id": 2001, "name": "Louis Hofmann", "character": "Jonas", "order": 0}],
                        "crew": [],
                    },
                },
            )
        return _mock_resp(404, {})

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        # 1. Extract & store movie features
        movie_feat = movie_feature_service.extract_and_store_features(27205, "movie")
        assert movie_feat["cache_status"] == "extracted"
        assert movie_feat["tmdb_id"] == 27205
        assert movie_feat["media_type"] == "movie"
        assert movie_feat["title"] == "Inception"
        assert movie_feat["release_year"] == 2010
        assert movie_feat["runtime_minutes"] == 148
        assert movie_feat["original_language"] == "en"
        assert movie_feat["genre_ids"] == [28, 878, 53]
        assert movie_feat["keyword_names"] == ["heist", "psychological", "twist ending"]
        assert movie_feat["directors"] == [{"id": 525, "name": "Christopher Nolan"}]
        assert len(movie_feat["cast"]) == 2
        assert "heist" in movie_feat["themes"]
        assert "psychological" in movie_feat["themes"]
        assert "plot_twist" in movie_feat["storytelling_patterns"]
        assert "suspenseful" in movie_feat["tone"]
        assert "genre:science_fiction" in movie_feat["normalized_tags"]
        assert "kw:heist" in movie_feat["normalized_tags"]
        assert "person:525" in movie_feat["normalized_tags"]
        assert "decade:2010s" in movie_feat["normalized_tags"]
        assert len(http_calls) == 1
        assert "keywords" in http_calls[0]["params"]["append_to_response"]

        # 2. Second retrieval uses persisted MongoDB features (0 additional TMDB HTTP calls!)
        cached_feat = movie_feature_service.extract_and_store_features(27205, "movie")
        assert cached_feat["cache_status"] == "persisted"
        assert cached_feat["id"] == movie_feat["id"]
        assert len(http_calls) == 1

        # 3. TV show with SAME tmdb_id (27205) extracts separately without collision
        tv_feat = movie_feature_service.extract_and_store_features(27205, "tv")
        assert tv_feat["media_type"] == "tv"
        assert tv_feat["title"] == "Dark"
        assert tv_feat["release_year"] == 2017
        assert tv_feat["runtime_minutes"] == 53
        assert tv_feat["original_language"] == "de"
        assert "time_travel" in tv_feat["themes"]
        assert "non_linear" in tv_feat["storytelling_patterns"]
        assert tv_feat["directors"] == [{"id": 1001, "name": "Baran bo Odar"}]
        assert len(http_calls) == 2

        # 4. Force refresh updates in-place without creating duplicate documents
        refreshed = movie_feature_service.extract_and_store_features(27205, "movie", force_refresh=True)
        assert refreshed["cache_status"] == "extracted"
        assert refreshed["id"] == movie_feat["id"]
        col = mongo.get_db()[MOVIE_FEATURES_COLLECTION]
        assert col.count_documents({"media_type": "movie", "tmdb_id": 27205}) == 1
        assert col.count_documents({"media_type": "tv", "tmdb_id": 27205}) == 1

        # 5. Batch loader reads both movie and TV features cleanly
        batch = movie_feature_service.load_features_for_items([(27205, "movie"), (27205, "tv")])
        assert set(batch.keys()) == {(27205, "movie"), (27205, "tv")}


def test_movie_feature_missing_metadata_api_failures_and_stale_fallback(db_app, monkeypatch):
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    mode = {"state": "minimal"}

    def fake_get(url, **kwargs):
        if mode["state"] == "404":
            return _mock_resp(404, {"status_message": "Not found"})
        if mode["state"] == "timeout":
            raise requests.exceptions.Timeout("TMDB timeout")
        # Minimal payload missing keywords, credits, runtime, release_date, overview
        return _mock_resp(
            200,
            {
                "id": 999,
                "title": "Minimal Film",
            },
        )

    monkeypatch.setattr("app.services.tmdb_service.requests.get", fake_get)

    with db_app.app_context():
        # 1. Missing metadata does not fail extraction
        feat = movie_feature_service.extract_and_store_features(999, "movie")
        assert feat["title"] == "Minimal Film"
        assert feat["genres"] == []
        assert feat["keywords"] == []
        assert feat["cast"] == []
        assert feat["directors"] == []
        assert feat["release_year"] is None
        assert feat["runtime_minutes"] is None

        # 2. Mark stored record as expired and clear TMDB cache, then simulate TMDB timeout -> returns stale persisted fallback
        mongo.get_db()[MOVIE_FEATURES_COLLECTION].update_one(
            {"media_type": "movie", "tmdb_id": 999},
            {"$set": {"expires_at": utc_now() - timedelta(hours=1)}},
        )
        mongo.get_db()[MOVIE_CACHE_COLLECTION].delete_many({})
        mode["state"] = "timeout"
        stale = movie_feature_service.extract_and_store_features(999, "movie")
        assert stale["cache_status"] == "stale_fallback"
        assert stale["title"] == "Minimal Film"

        # 3. Unstored item on 404 raises NotFoundError safely
        mode["state"] = "404"
        with pytest.raises(NotFoundError):
            movie_feature_service.extract_and_store_features(404404, "movie")

        # 4. Batch extraction isolates failed items cleanly
        mode["state"] = "timeout"
        batch_res = movie_feature_service.extract_features_batch([(999, "movie"), (404404, "movie")])
        assert batch_res["succeeded_count"] == 1
        assert batch_res["failed_count"] == 1
        assert batch_res["failed"][0]["tmdb_id"] == 404404

        # 5. Invalid inputs rejected
        with pytest.raises(ValidationError):
            get_movie_feature(-5, "movie")
        with pytest.raises(ValidationError):
            get_movie_feature(550, "podcast")
        with pytest.raises(AppError):
            movie_feature_service.extract_features_from_tmdb_payload({}, "movie")
