"""CareerCompass AI — Vercel serverless entrypoint for the FastAPI backend.

Vercel routes requests to files in the ``api/`` directory.  This module
exposes the FastAPI ASGI application so Vercel can serve the backend API
alongside the frontend static files.

Production configuration is expected via environment variables:

- ``APP_ENV=production``
- ``DATABASE_URL=postgresql+psycopg://...`` (Neon PostgreSQL)
- ``OPENAI_API_KEY=...``
- ``FRONTEND_ORIGINS=https://app.careercompass.example.com``
- ``TRUSTED_HOSTS=api.careercompass.example.com``
- ``LOG_LEVEL=INFO``

The vector store (Chroma) is a derived cache and is rebuilt from the knowledge
documents on startup.  It is not suitable for serverless ephemeral storage;
the ingestion pipeline should be run separately to populate the structured
PostgreSQL tables, which are the source of truth.
"""

from career_compass.main import create_app

app = create_app()
