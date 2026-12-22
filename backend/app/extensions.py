"""Centralised Flask extensions and MongoDB lifecycle management."""

from __future__ import annotations

import atexit
import logging
import time
from typing import Any

from flask import Flask
from flask_cors import CORS
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import ConfigurationError as PyMongoConfigurationError
from pymongo.errors import PyMongoError

from app.utils.db_indexes import clear_index_cache
from app.utils.errors import DatabaseConnectionError

logger = logging.getLogger(__name__)

cors = CORS()


class MongoDatabaseManager:
    """Centralised PyMongo client and database lifecycle manager."""

    def __init__(self) -> None:
        self._client: MongoClient[Any] | None = None
        self._db: Database[Any] | None = None
        self._database_name: str = "cinemate_db"
        self._config_error: str | None = None
        self._atexit_registered: bool = False

    @property
    def database_name(self) -> str:
        """Return the configured MongoDB database name."""
        return self._database_name

    @property
    def is_configured(self) -> bool:
        """Return True if a valid-looking MongoDB client is initialized."""
        return self._client is not None and self._config_error is None

    def init_app(self, app: Flask) -> None:
        """Initialize the PyMongo client from Flask application configuration."""
        self.close()

        mongo_uri = str(app.config.get("MONGO_URI", "")).strip()
        database_name = str(app.config.get("DATABASE_NAME", "cinemate_db")).strip() or "cinemate_db"
        timeout_ms = int(app.config.get("MONGO_SERVER_SELECTION_TIMEOUT_MS", 5000))

        self._database_name = database_name
        self._config_error = None

        if not mongo_uri:
            self._config_error = (
                "MONGO_URI is not configured. Set MONGO_URI in your environment or backend/.env."
            )
            logger.warning(
                "MongoDB client not initialized because MONGO_URI is missing",
                extra={"database": self._database_name},
            )
            app.extensions["mongo"] = self
            return

        if not (mongo_uri.startswith("mongodb://") or mongo_uri.startswith("mongodb+srv://")):
            self._config_error = (
                "MONGO_URI has an invalid scheme. Expected 'mongodb://' or 'mongodb+srv://'."
            )
            logger.error(
                "MongoDB client not initialized due to invalid MONGO_URI scheme",
                extra={"database": self._database_name},
            )
            app.extensions["mongo"] = self
            return

        try:
            client_cls = app.config.get("MONGO_CLIENT_CLASS") or MongoClient
            client_kwargs: dict[str, Any] = {
                "serverSelectionTimeoutMS": timeout_ms,
                "appname": "CineMate-Backend",
            }
            if client_cls is MongoClient:
                client_kwargs["maxPoolSize"] = int(app.config.get("MONGO_MAX_POOL_SIZE", 50))
                client_kwargs["connectTimeoutMS"] = int(app.config.get("MONGO_CONNECT_TIMEOUT_MS", 5000))
                client_kwargs["socketTimeoutMS"] = int(app.config.get("MONGO_SOCKET_TIMEOUT_MS", 10000))
            self._client = client_cls(mongo_uri, **client_kwargs)
            self._db = self._client[self._database_name]
            logger.info(
                "PyMongo client initialized",
                extra={
                    "database": self._database_name,
                    "timeout_ms": timeout_ms,
                },
            )
        except (PyMongoConfigurationError, PyMongoError, ValueError) as exc:
            self._client = None
            self._db = None
            self._config_error = (
                f"Failed to initialize MongoDB client ({type(exc).__name__}). "
                "Verify MONGO_URI format and DNS configuration."
            )
            logger.error(
                "MongoDB client initialization failed",
                extra={"database": self._database_name, "error_type": type(exc).__name__},
            )

        if not self._atexit_registered:
            atexit.register(self.close)
            self._atexit_registered = True

        app.extensions["mongo"] = self

    def get_client(self) -> MongoClient[Any]:
        """Return the active MongoClient or raise DatabaseConnectionError."""
        if self._config_error:
            raise DatabaseConnectionError(
                message=self._config_error,
                details={"database": self._database_name},
            )
        if self._client is None:
            raise DatabaseConnectionError(
                message="MongoDB client has not been initialized.",
                details={"database": self._database_name},
            )
        return self._client

    def get_db(self) -> Database[Any]:
        """Return the active cinemate_db Database instance."""
        client = self.get_client()
        if self._db is None:
            self._db = client[self._database_name]
        return self._db

    def ping(self) -> dict[str, Any]:
        """Verify live connectivity to MongoDB via the admin ping command."""
        client = self.get_client()
        started_at = time.perf_counter()
        try:
            client.admin.command("ping")
        except PyMongoError as exc:
            logger.error(
                "MongoDB ping failed",
                extra={"database": self._database_name, "error_type": type(exc).__name__},
            )
            raise DatabaseConnectionError(
                message=(
                    "Unable to reach MongoDB server. Verify MONGO_URI, network connectivity, "
                    "and Atlas IP access list."
                ),
                details={
                    "database": self._database_name,
                    "error_type": type(exc).__name__,
                },
            ) from exc

        latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
        return {
            "connected": True,
            "database": self._database_name,
            "latency_ms": latency_ms,
        }

    def close(self) -> None:
        """Close the MongoClient connection pool if open."""
        if self._client is not None:
            try:
                self._client.close()
                logger.info("PyMongo client closed", extra={"database": self._database_name})
            except Exception as exc:  # pragma: no cover - defensive cleanup
                logger.warning(
                    "Error while closing PyMongo client",
                    extra={"error_type": type(exc).__name__},
                )
            finally:
                self._client = None
                self._db = None
                clear_index_cache()
        else:
            clear_index_cache()


mongo = MongoDatabaseManager()
