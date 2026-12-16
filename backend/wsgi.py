"""Production WSGI entrypoint for Gunicorn / Waitress (Phase 6.4)."""

from __future__ import annotations

import os

from app import create_app
from app.services.job_service import start_background_worker

env_name = os.getenv("FLASK_ENV", "production")
application = create_app(env_name)
app = application

if os.getenv("ENABLE_EMBEDDED_WORKER", "true").strip().lower() in {"1", "true", "yes"}:
    start_background_worker(application, interval_seconds=int(os.getenv("WORKER_POLL_SECONDS", "60")))

if __name__ == "__main__":
    from waitress import serve

    port = int(os.getenv("PORT", "5000"))
    serve(application, host="0.0.0.0", port=port, threads=8)
