# CareerCompass AI — Production Deployment & Recovery Guide

This guide covers deploying the backend and frontend for a public release.
Nothing here invents credentials or claims a deployment succeeded; hosting
accounts, database instances and domains must be provided separately.

## 1. Required production environment variables

All variables are documented in `backend/.env.example`.  Copy it to `.env`
(never commit `.env`) and fill in values before deploying.

| Variable | Required in production | Example | Notes |
|---|---|---|---|
| `OPENAI_API_KEY` | Yes | `sk-...` | Live text generation |
| `APP_ENV` | Yes | `production` | Enables cookie Secure flag, HSTS, disabled docs |
| `FRONTEND_ORIGINS` | Yes | `https://app.careercompass.example.com` | Comma-separated; wildcard `*` rejected |
| `TRUSTED_HOSTS` | Yes | `api.careercompass.example.com` | Host-header validation; required |
| `DATABASE_URL` | Yes (PostgreSQL) | `postgresql+psycopg://u:p@host:5432/db` | Leave unset for SQLite dev only |
| `LOG_LEVEL` | No | `INFO` | Structured, secret-redacting logs |
| `DB_POOL_SIZE` | No | `5` | PostgreSQL connection pool |
| `DB_MAX_OVERFLOW` | No | `10` | |
| `VITE_API_BASE` | Yes (frontend) | `https://api.careercompass.example.com` | Frontend `vercel.json` env |

Never hard-code secrets or commit `.env`.

## 2. Backend deployment

A production-ready `Dockerfile` lives at `backend/Dockerfile`.  Build and run:

```
docker build -t careercompass-backend backend
docker run -e APP_ENV=production \
  -e DATABASE_URL=postgresql+psycopg://... \
  -e OPENAI_API_KEY=... \
  -e FRONTEND_ORIGINS=https://app.careercompass.example.com \
  -e TRUSTED_HOSTS=api.careercompass.example.com \
  -p 8001:8001 careercompass-backend
```

The image installs `psycopg[binary]` and `langgraph-checkpoint-postgres` so
durable PostgreSQL conversation/workflow checkpoints are available.  Without
them (or with SQLite), the app falls back to `AsyncSqliteSaver` and
conversation state does NOT survive restarts on PostgreSQL.

The container starts `uvicorn` with `--proxy-headers` so a trusted reverse
proxy (TLS termination) sets the correct scheme/host via `X-Forwarded-Proto`
and `X-Forwarded-Host`.  Cookies use Secure/HttpOnly/SameSite=Strict when
`APP_ENV=production`.

## 3. Frontend deployment (Vercel)

`vercel.json` at the repo root configures Vercel:

- Build: `npm ci && npm run build` in `frontend/`, output `frontend/dist`.
- Required env var `VITE_API_BASE` = production backend URL (no trailing slash).
- `/api/*` is rewritten to the backend; everything else serves the SPA.

Set `VITE_API_BASE` in the Vercel project settings (or `vercel.json` env) to
your production backend, e.g. `https://api.careercompass.example.com`.

## 4. Database migrations and initialization

Schema initialization (`initialize_schema`) runs inside the FastAPI lifespan on
every startup.  It is idempotent (`CREATE TABLE IF NOT EXISTS`, additive
`ALTER TABLE`) and never discards user data or downgrades schemas.

Migration version tracking:
- A `schema_migrations` table records the applied `SCHEMA_VERSION`.
- Startup records the version only if newer than the recorded one (no downgrade).
- Multiple instances starting concurrently is safe: DDL is idempotent and the
  version guard prevents redundant re-application.

Recommended deployment order (multi-replica):
1. Deploy one replica and let it run migrations.
2. Verify `/health` reports `database: connected`.
3. Roll out remaining replicas.

To test migrations against an empty database: start the app against a fresh
DB and confirm `/health` and `/ready` return OK.  To test against an existing
schema: start against the existing DB and confirm no errors and no data loss.

## 5. Persistent storage / rebuild strategy

- **Application database:** PostgreSQL (production) or SQLite file
  (`backend/data/career_compass.db`, dev only).  Back up PostgreSQL with your
  managed-database backup; back up the SQLite file for dev.
- **Vector store (Chroma):** `backend/data/vector_store` is a *derived cache*,
  not a system of record.  Rebuild it from the knowledge documents in
  `backend/data/knowledge_base/` via the retrieval ingest path on startup or a
  scheduled job.  Do not treat it as durable production storage.
- **Checkpoints:** SQLite file
  (`backend/data/career_compass_checkpoints.sqlite`, dev) or PostgreSQL
  (`langgraph-checkpoint-postgres`, production).  Conversation/workflow state
  survives restarts only with PostgreSQL checkpoints.

## 6. Health and readiness

- `GET /health` — application liveness + database connectivity
  (`database: connected` / `disconnected`).
- `GET /ready` — readiness: database reachable AND agent graph compiled.
  Returns `503` with reasons until both are true.

Use `/ready` for load-balancer readiness checks and `/health` for liveness.

## 7. CORS, cookies and domain

- CORS origins come from `FRONTEND_ORIGINS` (no wildcard in production).
- Host validation via `TRUSTED_HOSTS` (required in production).
- Session/CSRF cookies: Secure, HttpOnly (session), SameSite=Strict in
  production.
- The frontend (`VITE_API_BASE`) must call the production backend over HTTPS;
  `localhost` is only for local development.

## 8. Recovery

- Database: restore from PostgreSQL backup / SQLite file copy, then restart.
  Migrations are idempotent and safe to re-run.
- Vector store: delete `backend/data/vector_store` and restart; the ingest
  path rebuilds it from `backend/data/knowledge_base/`.
- Checkpoints (SQLite): restore the checkpoints SQLite file.  (PostgreSQL:
  restore the checkpoints schema via your managed-database backup.)

## 9. What is NOT covered here (external configuration boundary)

The following must be provided by you before this can go live; this document
does not invent or supply them:

- A production PostgreSQL instance and credentials (`DATABASE_URL`).
- A public domain and TLS termination (reverse proxy / load balancer).
- `FRONTEND_ORIGINS` and `TRUSTED_HOSTS` values for your domain.
- A Vercel project (not the unrelated "Nyondo Stock System" project).
- `OPENAI_API_KEY` for live generation.

Until these are configured, the application runs on SQLite/dev settings and
is not production-deployed.
