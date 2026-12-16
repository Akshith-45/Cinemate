"""Development and WSGI entry point for the CineMate backend."""

from __future__ import annotations

import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = bool(app.config.get("DEBUG", False))
    app.run(host=host, port=port, debug=debug)
