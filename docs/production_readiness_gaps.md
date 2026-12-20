# Production Readiness Gaps — CareerCompass AI

Assessment of gaps before global public deployment. Each gap lists the risk and
the minimal remediation path. Nothing here requires new infrastructure or
services beyond what the modular monolith already uses.

## 1. Persistent vector storage in production

**Gap:** ChromaDB persists to `backend/data/vector_store`, a local directory on
the application host. This is not durable, replicated, or backed up; a host
failure loses the index.

**Risk:** Index loss on redeployment/host replacement; no point-in-time recovery.

**Remediation:** Treat the vector store as a derived cache, not a system of
record. Store the source of truth (knowledge documents + structured knowledge
tables in PostgreSQL/SQLite) and rebuild the vector index on startup or via a
scheduled ingestion job. Document the rebuild procedure. Do not expose
`backend/data/...` paths as production storage.

## 2. Database migration and backup strategy

**Gap:** Migrations are idempotent `ALTER TABLE`/SQL applied at startup. There is
no migration versioning, rollback, or automated backup of the SQLite database.

**Risk:** Failed migration leaves schema partially applied; data loss with no
recovery point.

**Remediation:** Add a `schema_migrations` table recording applied migration
ids and timestamps; make migrations transactional where SQLite supports it.
Schedule regular SQLite `.backup` / file copies to object storage; test restore.

## 3. Embedding costs and latency

**Gap:** Local `all-MiniLM-L6-v2` embeddings run on the application host (CPU).
No cost (good), but latency scales with knowledge-base size and concurrent
retrievals; no batching or caching of query embeddings.

**Risk:** P99 retrieval latency under concurrent load; CPU contention with the
LLM tool chain.

**Remediation:** Cache query embeddings by hash (short TTL). Cap
`max_concurrent_tool_executions`. Monitor retrieval latency. Consider a smaller
or quantized embedding model if latency proves problematic.

## 4. Indexing resource consumption

**Gap:** Ingestion re-reads and re-chunks all knowledge documents and rebuilds
the in-memory keyword index on every `ingest()` call. No incremental delta at
the Chroma level beyond file-hash skipping.

**Risk:** CPU/memory spike on knowledge-base updates.

**Remediation:** Ingestion already skips unchanged files by SHA-256 hash. Add a
rate limit / lock so only one ingestion runs at a time. Run ingestion off the
request path (background job) for large updates.

## 5. Multi-user isolation

**Gap:** Knowledge base is a shared, global read-only index (correct: no private
user data in it). Tool executions and conversations are user-scoped via
`user_id` and conversation ownership. No cross-user leakage in RAG.

**Risk:** Low for RAG (public knowledge only). Moderate if private CVs were ever
ingested — explicitly prohibited.

**Remediation:** Keep the RAG index public and user data strictly scoped. Add a
test asserting no `user_id` or personal data is written to vector metadata.

## 6. Request limits and abuse prevention

**Gap:** Rate limits exist for auth, chat, streaming, guided workflows, and
approvals. Retrieval (`retrieve_career_knowledge`) shares the general
`chat_requests_per_minute` bucket but has no dedicated retrieval quota or
per-user retrieval cap.

**Risk:** A user could issue many retrieval requests to drive up embedding/LLM
cost.

**Remediation:** Add a dedicated `retrieval_requests_per_minute` setting and
bucket. Count retrievals against `daily_user_request_limit`.

## 7. Observability and error monitoring

**Gap:** Token usage is logged. No structured logging of retrieval latency,
retrieval hit/miss, citation coverage, or fallback-to-no-evidence events. No
alerting.

**Risk:** Silent degradation of retrieval quality; no signal when the knowledge
base is empty or stale.

**Remediation:** Add structured log events for retrieval (query hash, result
count, latency, whether threshold was hit). Add a health check reporting
vector-store chunk count and last ingestion timestamp.

## 8. Deployment and recovery

**Gap:** No documented deployment procedure, no rollback plan, no blue/green or
canary strategy. Application is a single monolith.

**Risk:** Extended downtime on failed deploy; no fast rollback.

**Remediation:** Document deploy/rollback steps. Because the vector index is
derived, rollback = redeploy previous image + rebuild index from source data.

## 9. Data-source update procedures

**Gap:** No scheduled process to refresh ISCO/ESCO/O*NET/ILOSTAT/World Bank/
ISCED datasets. Licence/attribution tracking exists at schema level but no
update workflow.

**Risk:** Occupational guidance becomes stale; licence drift unnoticed.

**Remediation:** Add an ingestion job that checks each `dataset_versions`
entry for a newer version, downloads only after checking storage/licence,
records checksum, and marks stale versions. Surface a "data last updated" stamp
in the UI.

## Already satisfied (no work needed)

- Authentication, authorization, CSRF, quotas, rate limits, idempotency and
  security controls are preserved.
- Persistent per-user settings (Batch 1) intact.
- No private CVs or personal user data in the shared RAG index.
- No new dependencies introduced (embedding model, ChromaDB, SQLAlchemy all
  pre-existing).
