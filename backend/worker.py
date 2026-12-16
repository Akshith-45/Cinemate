"""Standalone production background job worker entrypoint (Phase 6.4)."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time

from app import create_app
from app.extensions import mongo
from app.services import job_service

logger = logging.getLogger(__name__)
_running = True


def _handle_stop(signum, frame):
    global _running
    _running = False


def main() -> int:
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    env_name = os.getenv("FLASK_ENV", "production")
    poll_interval = max(5, int(os.getenv("WORKER_POLL_SECONDS", "15")))
    app = create_app(env_name)

    with app.app_context():
        logger.info("Standalone background worker started", extra={"poll_interval": poll_interval})
        try:
            while _running:
                try:
                    job_service.run_worker_tick()
                except Exception as exc:
                    logger.warning("Worker tick error", extra={"error_type": type(exc).__name__})
                for _ in range(poll_interval):
                    if not _running:
                        break
                    time.sleep(1)
        finally:
            logger.info("Standalone background worker shutting down cleanly")
            mongo.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
