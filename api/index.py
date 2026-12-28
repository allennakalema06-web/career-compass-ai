"""CareerCompass AI — Vercel serverless entrypoint for the FastAPI backend.

Vercel routes requests to files in the ``api/`` directory.  This module
exposes the FastAPI ASGI application so Vercel can serve the backend API
alongside the frontend static files.

The backend package lives under ``backend/src/``.  Vercel invokes this
function with the repository root as the working directory, so
``backend/src`` is added to ``sys.path`` here to make ``career_compass``
importable regardless of how the runtime sets the path.

Production configuration is expected via Vercel environment variables:

- ``APP_ENV=production``
- ``DATABASE_URL=postgresql+psycopg://...`` (Neon PostgreSQL for user data
  and LangGraph checkpoints)
- ``OPENAI_API_KEY=...`` (or ANTHROPIC_API_KEY / GEMINI_API_KEY)
- ``FRONTEND_ORIGINS=https://app.careercompass.example.com``
- ``TRUSTED_HOSTS=api.careercompass.example.com``
- ``LOG_LEVEL=INFO``
- ``VITE_API_BASE`` (left empty on Vercel so the frontend calls the same
  origin; ``/api/*`` is routed here by ``vercel.json``)

Notes:

* The derived Chroma vector cache is NOT suitable for serverless ephemeral
  storage.  It is rebuilt from the knowledge documents on startup; the
  ingestion pipeline populates the structured PostgreSQL tables separately.
* Python dependencies must be installable on the chosen runtime (see the
  root ``requirements.txt``).  This entrypoint has not been deployed to
  Vercel, so end-to-end Vercel routing has not been verified.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure the backend package (backend/src) is importable from the Vercel
# project root regardless of the current working directory.
_BACKEND_SRC = Path(__file__).resolve().parents[1] / "backend" / "src"
if str(_BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(_BACKEND_SRC))

from career_compass.main import create_app

app = create_app()
