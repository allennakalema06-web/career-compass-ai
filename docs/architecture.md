# CareerCompass AI — Architecture

## 1. Problem

Career navigation requires researching occupations, analysing job descriptions, and building structured learning plans across many sources. CareerCompass AI provides a single conversational agent that retrieves grounded occupational knowledge, analyses postings, identifies skill gaps, generates roadmaps, and produces user-approved outputs.

## 2. Target users

Students, graduates, career changers, and early-career professionals exploring roles across technology, healthcare, business, finance, engineering, creative, law, hospitality, trades, and other sectors.

## 3. Agent purpose

A genuine LangGraph agent that guides users through career exploration with multi-step reasoning, tool use, and human-in-the-loop approval before any output is finalised.

## 4. Agent architecture & execution flow

```
[User] --> React Frontend --> FastAPI --> LangGraph StateGraph
                                             |
                                       [Guard: input screening]
                                             |
                                       [Route: classify intent]
                                             |
                                  +----------+----------+----------+
                                  |          |          |          |
                              [job_analysis] [skills_gap] [roadmap] [rag] [chat/clarify]
                                  |          |          |          |
                              [Tool: execute]  <--+          |
                                  |                          |
                                   +----------+---------------+
                                              |
                                        [Draft: grounded LLM response]
                                              |
                                +-------------+--------------+
                                |                          |
                            [chat/rag]              [job_analysis/skills_gap/roadmap]
                                |                          |
                          [direct response]     [Human-in-the-loop: Approve / Reject / Revise]
                                |                          |
                                +-------------+--------------+
                                               |
                                         [Finalize: persist output]
                          [Finalise & persist to SQLite]
```

- **State schema (`AgentState`):** conversation_id, user_message, messages, route, tool_name, tool_args, tool_result, `tool_chain`, `tool_chain_index`, `tool_chain_results`, `tool_chain_args`, draft_output, approval_status, approval_payload, step_count, error, user_preferences
- **Tool chaining:** the graph can execute at most three distinct registered tools and stores validated per-tool arguments and results. Roadmap provenance is issued by the server for a current chain and is not caller-controlled.
- **Checkpointer:** official LangGraph SQLite saver persists thread state and interrupt/resume state in `backend/data/career_compass_checkpoints.sqlite` by default; `CHECKPOINT_DB_PATH` overrides the path
- **Application database:** separate SQLAlchemy + SQLite file for conversations, messages, tool executions, token usage, and preferences
- **Execution limit:** max 10 graph steps per request; explicit stop on approval/rejection/cancel

## 5. Tools

| Tool | Purpose | Permissions |
|---|---|---|
| `analyze_job_description` | Extracts responsibilities, requirements, skills, keywords from a job posting | Read-only + LLM |
| `analyze_skills_gap` | Compares current skills to a target role; returns gaps and bridge strategy | Read-only + LLM |
| `generate_learning_roadmap` | Builds a milestone-based learning plan tailored to weekly hours | Read-only + LLM |
| `retrieve_career_knowledge` | Semantic search over the career knowledge base (Agentic RAG) | Read-only + local vector store |
| `fetch_practical_info` | Read-only public career info with graceful offline degradation | Read-only external API |

Each tool has a Pydantic `args_schema` with validated inputs and returns a structured `ToolResult`.

## 6. State & memory boundaries

- **Short-term:** LangGraph checkpointer thread state (message history within a conversation)
- **Long-term:** SQLite archive of conversations, messages, tool executions, token usage, and user preferences
- **Boundary:** the LLM never writes directly to the database; all writes go through tool/graph nodes after validation

## 7. Human approval points

- Before any draft output is finalised and saved (mandatory interrupt)
- On revision requests, the loop returns to drafting
- Destructive actions (delete conversation) require confirmation

## 8. Security controls

- Input guardrails: regex screening for prompt injection, jailbreak, exfiltration, rubric tampering, credential fabrication, code/XSS injection
- XML boundary wrapping for untrusted data
- Output validation via Pydantic schemas
- API keys only in `.env`/environment (never logged or returned); errors are redacted
- Per-request step cap (10) to prevent runaway loops
- No authentication in v1 (documented limitation)

## 9. Error handling & recovery

- Bounded retries with exponential backoff on LLM/API calls
- Graceful degradation to offline/demo responses when external services are unavailable
- Per-node try/except with user-facing error messages
- Invalid tool inputs return clarification requests, not crashes

## 10. Optional tasks implemented (bonus)

**Medium:** M1 token/cost tracking, M2 memory, M3 external API, M8 security guards  
**Hard:** H1 Agentic RAG, H2 LangSmith observability configuration

## 11. UI structure

React + TypeScript + Vite + Tailwind:
- Landing page
- Dashboard (system status)
- Agent chat workspace (streaming + approve/reject/revise)
- Job analysis form
- Skills gap form
- Learning roadmap form
- Conversation history
- Settings (developer configuration, separate from UX)

## 12. Testing

- `backend/tests/`: 21 pytest tests covering tools, security guardrails, memory persistence, cost tracking, and agent graph/guard nodes
- `frontend/tests/`: Vitest component tests

Run with `uv run pytest tests/` (backend) and `npm test` (frontend).

## 13. Dependency Security (Phase 4)

### 13.1 Completed checks

- Frontend dependencies upgraded (prior cycle) and verified: react-router-dom 7.18.7, react 18.3.1, vite 7.3.8, vitest 4.1.12, @vitejs/plugin-react 5.1.2, typescript 5.9.3, @playwright/test 1.65.2. Node v26.8.2 satisfies the `^20.19.0 || >=22.12.0` engine constraint.
- `npm ci`: clean install, 358 packages.
- `npm audit`: 0 vulnerabilities.
- `npm audit --omit=dev`: 0 vulnerabilities.
- TypeScript `tsc --noEmit`: clean.
- Vitest: 2 files, 7 tests passed.
- Production build `npm run build`: passed.
- Playwright smoke tests: 4/4 passed (chromium). Live AI acceptance tests intentionally not run (require `CAREERCOMPASS_LIVE_ACCEPTANCE=1` and live model calls).
- Backend `uv run pytest --basetemp .pytest-tmp`: 64 passed, 0 failed, 0 errors, 0 skipped.
- Backend `uv run ruff check .`: all checks passed.
- Backend `uv audit`: 4 known vulnerabilities, all in chromadb 1.5.9; no fix versions available.

### 13.2 ChromaDB vulnerability assessment (residual risk)

chromadb 1.5.9 carries four advisories (CVE-2026-45829 pre-auth code injection; CVE-2026-45830 authenticated cross-tenant data access; CVE-2026-45831 SimpleRBACAuthorizationProvider scope bypass; CVE-2026-45833 code injection). `uv audit` reports no fix version for any.

Assessment: **the vulnerabilities exist in the dependency but the attack paths are not present in this deployment.**
- ChromaDB is instantiated as an embedded `PersistentClient` (`backend/src/career_compass/rag/retriever.py:95-98`), local filesystem only (`backend/data/vector_store/`), no `HttpClient`, no server port, no network exposure.
- No `SimpleRBACAuthorizationProvider`, no `trust_remote_code`, no `allow_reset`, no tenants/databases.
- Single application-managed collection (`career_knowledge_base`), written only by the agent retrieval tool.

Do not replace ChromaDB or redesign RAG solely to clear the audit warning. Mitigation: keep ChromaDB embedded/local-only, restrict filesystem access to `backend/data/vector_store/`, and upgrade when a patched chromadb compatible with `langchain-chroma>=1.1.0` (requires `chromadb>=1.5.5`) is released.

### 13.3 Known environmental items

- esbuild 0.28.2 postinstall script skipped by npm 11 `install-scripts` allowlist (script-policy control, not a vulnerability). The win32 binary is present and the build passes.
- Backend pytest previously failed setup with `WinError 5` on the system temp dir; resolved by running with `--basetemp .pytest-tmp`. `.pytest-tmp/` is gitignored.

## 14. Submission-critical security (Phase 5)

The following security controls were implemented and verified for the submission:

### 14.1 Conversation deletion with LangGraph checkpoint cleanup

A `conversation_threads` mapping table (`backend/src/career_compass/db/models.py`) durably links each user conversation to the LangGraph `thread_id`s (`f"{user_id}:{workflow_id}"`) created for its chat/workflow runs. Checkpoints are stored in the separate LangGraph checkpoint SQLite database. On `DELETE /api/conversations/{id}`, the backend deletes exactly that user's conversation's checkpoints and writes rows from the checkpointer DB, then removes the thread mappings and the conversation row. Cross-user isolation is preserved: another user's checkpoints are never touched.

### 14.2 Account deletion with re-authentication

`DELETE /api/account` requires an authenticated CSRF-valid session and password re-authentication (`_verify_password`). On success it removes the user's conversations (with checkpoint cleanup), sessions, daily usage records, token-usage logs, and the user row, then clears the session cookies.

### 14.3 Security headers

Every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and a restrictive `Content-Security-Policy`; `Strict-Transport-Security` is added in production.

### 14.4 CORS restriction

CORS now advertises explicit methods (`GET, POST, PUT, DELETE, OPTIONS`) and headers (`Content-Type, X-CSRF-Token, Authorization`) instead of wildcards, restricted to `FRONTEND_ORIGINS` with credentials.

### 14.5 Production documentation and config

Interactive API documentation (`/docs`, `/redoc`, `/openapi.json`) is disabled when `APP_ENV=production`. Startup fails fast in production when `OPENAI_API_KEY` is missing.

### 14.6 Verification

Added `backend/tests/test_phase5_security.py` (8 tests): conversation/checkpoint deletion, cross-user delete rejection, account deletion re-auth, security headers, CORS method/header restriction, production docs disabling, and startup config validation. Full backend suite: 73 passed (including a new test confirming direct chat returns without approval). Frontend: Vitest 7 passed, TypeScript clean, production build succeeds, Playwright smoke 4/4 passed.

### 14.7 User experience improvements

- **Microphone (VoiceRecorder)**: SpeechRecognition is initialised on mount via a `useEffect` (the previous `useCallback` was never invoked, so the microphone was non-functional). Permission-denied, unsupported-browser, and recording-error states are shown; microphone tracks are released on stop and unmount. Recognised text is inserted into the composer, not sent automatically.
- **Message presentation**: User messages use solid readable text on the primary background with a copy action. Assistant message actions (copy, read-aloud, regenerate) sit below the message, bottom-left aligned, with tooltips and accessible labels. A "more actions" menu offers like/dislike, edit-and-resend, retry, and conversation deletion.
- **Human-in-the-loop separation**: Ordinary `chat` and `rag` routes return direct conversational answers without an approval interruption. Approval is reserved for guided workflows (`job_analysis`, `skills_gap`, `roadmap`). `finalize_node` persists assistant output for both approved guided workflows and direct chat/rag responses.
- **Conversation titles**: Titles are generated from the first user message (truncated at 60 characters, word-boundary aware) and persist in the dashboard, history, and conversation navigation.
- **Example prompts**: Empty conversations show clickable example prompts that populate the composer.
- **Sample job descriptions**: The Job Analysis page offers labelled entry-level and junior sample job descriptions for testing, clearly marked as demonstration examples.

