"""Independent Recommendation Engine Research Subsystem for CineMate.

Completely self-contained research package. Must NEVER be imported by active
production application code (`backend/app` or `frontend/src`).
"""

from __future__ import annotations

__all__ = ["__version__"]
__version__ = "1.0.0-research"
