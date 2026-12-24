# CareerCompass AI — backend production image.
#
# Build:
#   docker build -t careercompass-backend backend
# Run (production, PostgreSQL):
#   docker run -e APP_ENV=production -e DATABASE_URL=postgresql+psycopg://... \
#     -e OPENAI_API_KEY=... -e FRONTEND_ORIGINS=https://app.careercompass.example.com \
#     -e TRUSTED_HOSTS=api.careercompass.example.com -p 8001:8001 careercompass-backend
#
# The image installs the optional PostgreSQL + LangGraph Postgres checkpointer
# dependencies so durable conversation/workflow checkpoints work on a managed
# PostgreSQL database.  Without them, the app falls back to SQLite checkpoints
# and conversation state does NOT survive restarts on PostgreSQL.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production

WORKDIR /app

# System deps needed to build psycopg[binary] from source if wheels are unavailable.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# Backend dependencies.
COPY backend/pyproject.toml ./pyproject.toml
RUN pip install --upgrade pip && \
    pip install -e . && \
    pip install "psycopg[binary]" "langgraph-checkpoint-postgres"

# Application code.
COPY backend/src ./src
COPY backend/.env.example ./.env.example

# Migration + health-check readiness: run schema initialization, then start uvicorn.
# NOTE: database migrations run inside the app lifespan (initialize_schema), so a
# single leader instance should perform the migration to avoid races.  With
# multiple replicas, scale up one at a time or run migrations as a one-off job
# before rolling out.
EXPOSE 8001
CMD ["uvicorn", "career_compass.main:app", "--host", "0.0.0.0", "--port", "8001", "--proxy-headers"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -sf http://127.0.0.1:8001/health || exit 1
