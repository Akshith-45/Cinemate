"""Shared pytest fixtures for CineMate backend tests."""

from __future__ import annotations

import io
import mongomock
import pytest
from PIL import Image

from app import create_app
from app.extensions import mongo


@pytest.fixture()
def app():
    """Create a Flask application configured for Stage 1 foundation tests."""
    application = create_app(
        config_name="testing",
        config_overrides={
            "SECRET_KEY": "test-secret-key",
            "MONGO_URI": "",
            "DATABASE_NAME": "cinemate_db",
            "FRONTEND_URL": "http://localhost:5173",
        },
        load_env=False,
    )
    yield application
    mongo.close()


@pytest.fixture()
def client(app):
    """Return a Flask test client without MongoDB configured."""
    return app.test_client()


@pytest.fixture()
def db_app():
    """Create a Flask application backed by an isolated mongomock test database."""
    from app.services import ai_provider_service

    ai_provider_service.reset_ai_metrics()
    mock_client = mongomock.MongoClient()

    application = create_app(
        config_name="testing",
        config_overrides={
            "SECRET_KEY": "test-secret-key",
            "MONGO_URI": "mongodb://localhost:27017",
            "DATABASE_NAME": "cinemate_db",
            "FRONTEND_URL": "http://localhost:5173",
            "GOOGLE_CLIENT_ID": "test-google-client-id.apps.googleusercontent.com",
            "CLOUDINARY_CLOUD_NAME": "test-cloud",
            "CLOUDINARY_API_KEY": "test-key",
            "CLOUDINARY_API_SECRET": "test-secret",
            "AUTH_RATE_LIMIT_MAX": 20,
            "AUTH_RATE_LIMIT_WINDOW_SECONDS": 60,
            "MAX_PROFILE_IMAGE_BYTES": 1024 * 1024,
            "MONGO_CLIENT_CLASS": lambda *args, **kwargs: mock_client,
        },
        load_env=False,
    )
    yield application
    mongo.close()


@pytest.fixture()
def db_client(db_app):
    """Return a Flask test client backed by mongomock."""
    return db_app.test_client()


def make_test_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (32, 32)) -> bytes:
    """Generate valid in-memory image bytes for upload tests."""
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=(37, 99, 235))
    img.save(buf, format=fmt)
    return buf.getvalue()
