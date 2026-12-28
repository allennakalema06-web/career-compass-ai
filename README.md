# CareerCompass AI

**An AI-powered career exploration and planning assistant.**

CareerCompass AI helps people explore career opportunities, understand job requirements, identify skills gaps, and create personalised learning roadmaps. It combines AI agent orchestration, knowledge-base retrieval, conversational context, and human review to provide structured and evidence-aware career guidance.

The application supports job description analysis, skills gap analysis, personalised learning roadmaps, cited career knowledge retrieval, streaming conversations, and persistent conversation history.

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [AI and Agent Workflow](#ai-and-agent-workflow)
- [Knowledge Base and RAG](#knowledge-base-and-rag)
- [Memory and Persistence](#memory-and-persistence)
- [Human-in-the-Loop Review](#human-in-the-loop-review)
- [Security and Responsible AI](#security-and-responsible-ai)
- [Project Structure](#project-structure)
- [Requirements](#requirements)
- [Installation and Setup](#installation-and-setup)
- [Environment Configuration](#environment-configuration)
- [Running the Application](#running-the-application)
- [API Overview](#api-overview)
- [Testing and Verification](#testing-and-verification)
- [Limitations and Future Improvements](#limitations-and-future-improvements)

## Overview

CareerCompass AI is designed to make career planning more structured, accessible, and actionable.

Rather than providing only generic career advice, the application supports specific career-development tasks:

- Understanding job descriptions and their requirements.
- Comparing existing skills against target-role requirements.
- Identifying knowledge and experience gaps.
- Developing structured learning roadmaps.
- Retrieving relevant career information from a curated knowledge base.
- Maintaining conversation history across sessions.
- Reviewing consequential AI-generated recommendations before finalisation.

The system distinguishes between information supported by retrieved knowledge-base sources and general AI-generated suggestions. When the available knowledge does not support an answer, it communicates that limitation instead of inventing citations.

## Key Features

### 1. AI Career Assistant

An interactive conversational assistant for career exploration, professional development, and career-related questions.

Features include:
- Conversational career guidance.
- Contextual conversation history.
- Streamed responses.
- Available model selection through a backend-configured allowlist.
- Copy and read-aloud message actions.
- Message feedback and regeneration options.

### 2. Job Description Analysis

Users can submit job descriptions for structured analysis.

The application supports:
- Identifying job requirements.
- Analysing required skills and qualifications.
- Highlighting important role expectations.
- Retrieving relevant career knowledge where applicable.
- Presenting structured analysis for user review.

Sample entry-level and junior job descriptions are available for demonstration and testing. These are examples, not actual job vacancies.

### 3. Skills Gap Analysis

Helps users understand the difference between their existing skills and the skills required for a target career or position.

The workflow supports:
- Identifying relevant existing capabilities.
- Highlighting missing or underdeveloped skills.
- Organising development priorities.
- Providing actionable recommendations supported by available evidence.

### 4. Personalised Learning Roadmaps

Generates structured learning plans based on a user's career-development goals.

Roadmaps can include:
- Learning phases and milestones.
- Recommended skills and topics.
- Practical projects.
- Learning activities and resources.
- Portfolio development suggestions.

### 5. Evidence-Based Career Knowledge Retrieval

Uses Retrieval-Augmented Generation (RAG) to retrieve relevant information from a curated career knowledge base.

Retrieved sources can be cited in supported responses, helping users distinguish documented information from general AI suggestions.

### 6. Streaming Conversations

The chat interface supports real-time response streaming using Server-Sent Events (SSE).

Instead of waiting for the entire response, users can receive generated content progressively.

### 7. Persistent Conversation History

Users can:
- Create and access conversations.
- View previous messages.
- Rename conversations.
- Search conversation titles.
- Delete individual conversations.
- Delete their accounts and associated application data.

### 8. Voice Input

The chat composer supports browser-based speech recognition.

Recognised speech is inserted into the message composer so users can review and edit it before sending.

### 9. Human-in-the-Loop Approval

Consequential guided workflows support approval, rejection, and revision before their outputs are finalised.

This keeps users involved in decisions rather than allowing the AI workflow to treat every generated recommendation as automatically approved.

### 10. Usage and Dashboard Statistics

The application provides:
- Conversation statistics.
- Job analysis counts.
- Learning roadmap counts.
- Token usage summaries.
- Estimated model-generation costs.

## Technology Stack

CareerCompass AI uses a Python-based backend, a React frontend, and an AI agent architecture.

| Category | Technology | Purpose |
|---|---|---|
| Backend language | Python 3.12 | Backend application logic |
| Backend framework | FastAPI | REST API development and request handling |
| API validation | Pydantic | Request and response validation |
| ASGI server | Uvicorn | Runs the FastAPI application |
| Frontend library | React | User interface development |
| Frontend build tool | Vite | Development server and production builds |
| AI orchestration | LangGraph | Agent workflow execution and state management |
| AI provider | OpenAI API (platform-configured) | Language-model generation via provider-independent service |
| Vector database | ChromaDB | Vector storage and semantic retrieval |
| Embeddings | Sentence Transformers | Text embedding generation |
| Embedding model | all-MiniLM-L6-v2 | Converts text into vector representations |
| Relational database | SQLite (dev) / PostgreSQL (production) | Application data persistence |
| Database toolkit | SQLAlchemy | Database models and queries |
| Agent persistence | LangGraph SQLite/PostgreSQL Checkpointer | Persistent agent workflow state |
| Backend testing | pytest | Backend automated testing |
| Frontend testing | npm test | Frontend automated testing |
| Browser testing | Playwright | Browser-based application testing |
| Python code quality | Ruff | Python linting |
| Python dependency management | uv | Python package and environment management |
| JavaScript dependency management | npm | Frontend package management |

**Additional implementation technologies:**

- RESTful HTTP APIs for frontend/backend communication.
- Server-Sent Events for streamed responses.
- ASGI middleware for CORS, request-size restrictions, and security headers.
- scrypt password hashing.
- HttpOnly session cookies and CSRF protection.

## System Architecture

CareerCompass AI follows a modular backend architecture with a separate frontend application.

The frontend communicates with the backend through FastAPI endpoints. FastAPI validates incoming requests, manages authentication and application data, and invokes the LangGraph workflows.

LangGraph coordinates the AI processing flow, while supporting components provide language-model access, knowledge retrieval, and persistent workflow state.

### High-Level Architecture

```mermaid
flowchart TD
    U[User] <--> F[React Frontend]
    F <-->|HTTP / SSE| API[FastAPI Backend]

    API --> AUTH[Authentication and Security]
    API --> MEM[Conversation Manager]
    API --> AGENT[LangGraph Agent]

    AGENT --> ROUTER[Intent Routing]
    ROUTER --> CHAT[Conversational Response]
    ROUTER --> TOOLS[Specialist Workflows]

    TOOLS --> JOB[Job Analysis]
    TOOLS --> GAP[Skills Gap Analysis]
    TOOLS --> ROADMAP[Learning Roadmap]
    TOOLS --> RAG[Knowledge Retrieval]

    RAG --> CHROMA[ChromaDB]
    RAG --> KB[Markdown Knowledge Base]

    CHAT --> LLM[OpenAI API]
    TOOLS --> LLM

    MEM --> DB[(SQLite Database / PostgreSQL)]
    AGENT --> CHECKPOINT[(SQLite / PostgreSQL Checkpoints)]

    AGENT --> REVIEW[Human Approval]
    REVIEW --> API
    API --> F
```

### Architectural Responsibilities

**Frontend**
- Presents the application interface.
- Collects user input.
- Displays AI responses and workflow results.
- Manages conversation interactions.
- Supports streaming, voice input, and message actions.

**FastAPI Backend**
- Exposes application endpoints.
- Validates requests and responses.
- Handles authentication and authorisation.
- Manages conversations and application data.
- Enforces usage limits.
- Invokes AI workflows.
- Streams responses to the frontend.

**LangGraph Agent**
- Manages the agent's workflow state.
- Coordinates routing and specialist processing.
- Executes the configured workflow.
- Supports persistent checkpoints.
- Handles human approval interruptions.

**Knowledge Retrieval**
- Embeds and indexes career knowledge documents.
- Retrieves relevant information.
- Supplies source material to supported AI workflows.

**Persistence**
- Stores application records in SQLite.
- Stores durable LangGraph checkpoints separately.
- Maintains conversation and workflow continuity.

## AI and Agent Workflow

CareerCompass AI uses LangGraph to coordinate structured AI workflows.

When a user submits a request, the backend prepares the relevant conversation and workflow information before invoking the compiled graph.

The workflow can use the user's request, conversation context, selected model, workflow type, and workflow arguments to determine the appropriate processing path.

### Typical Processing Flow

1. The user submits a career-related request.
2. FastAPI validates the request and checks the authenticated session.
3. The backend retrieves relevant conversation history.
4. An initial agent state is constructed.
5. LangGraph executes the configured workflow.
6. The workflow routes the request to the appropriate processing path.
7. Relevant tools and knowledge retrieval are used where applicable.
8. The language model generates a response.
9. The workflow returns its state to the backend.
10. FastAPI returns the result to the frontend or streams it progressively.

### Specialist Workflows

The application supports guided workflows for:

- Job description analysis.
- Skills gap analysis.
- Learning roadmap generation.

These workflows can retrieve relevant career knowledge and support human review before finalisation.

Ordinary conversational questions do not automatically trigger knowledge-base retrieval or an approval interruption.

## Knowledge Base and RAG

CareerCompass AI uses Retrieval-Augmented Generation (RAG) to support evidence-based career guidance.

The knowledge base consists of five Markdown source documents tracked in the repository.

### Retrieval Process

1. Source documents are loaded from the knowledge-base directory.
2. Text is processed into chunks for retrieval.
3. Sentence Transformers generates embeddings.
4. ChromaDB stores the generated vector index.
5. User requests requiring career evidence trigger retrieval.
6. Relevant retrieved information is provided to the AI workflow.
7. The response can reference retrieved sources.

The application uses the `all-MiniLM-L6-v2` embedding model by default.

ChromaDB runs as an embedded local persistent client. Its generated vector index is stored locally and is not included in the Git submission.

### RAG Behaviour

Knowledge-base retrieval is selective rather than automatic for every message.

- Ordinary conversational chat uses the language model's general knowledge.
- Evidence-based career questions can use the RAG route.
- Guided workflows retrieve relevant career information when applicable.
- Retrieved citations are validated against available sources.
- Unsupported knowledge-base claims should not be presented as verified evidence.

### Knowledge Base Location

```text
backend/
└── data/
    ├── knowledge_base/
    │   ├── *.md
    └── vector_store/
```

The Markdown source documents are version-controlled. The generated vector index is local-only and ignored by Git.

To explicitly rebuild the index, run:

```powershell
cd backend
uv run python -c "from career_compass.rag.retriever import retriever; print(retriever.ingest())"
```

The embedding model is downloaded on first use if it is not already cached.

## Memory and Persistence

The application maintains separate persistence mechanisms for conversation data and agent workflow state.

### Conversation Memory

Conversation information is managed through the application's memory manager and stored in the application database.

This supports:
- Conversation creation.
- Message storage.
- Retrieval of recent conversation history.
- Conversation listing and renaming.
- Conversation deletion.
- User-specific conversation access.

Recent conversation messages are included in the agent input to provide conversational context.

### Agent Workflow Persistence

LangGraph uses an asynchronous SQLite checkpointer to persist workflow state.

This allows pending approval workflows to survive backend restarts when the same checkpoint database is reused.

The application associates workflow threads with authenticated user and workflow identifiers.

### Database Files

By default, the application uses SQLite database files:

```text
backend/data/
├── career_compass.db
└── career_compass_checkpoints.sqlite
```

The first stores application data. The second stores LangGraph checkpoints and workflow state.

For production deployment, set `DATABASE_URL` to a PostgreSQL connection string (e.g. Neon PostgreSQL):

```env
DATABASE_URL=postgresql+psycopg://user:password@host:5432/database
```

When PostgreSQL is configured, the application uses connection pooling and the LangGraph PostgreSQL checkpointer for durable conversation and workflow persistence across restarts and deployments. SQLite remains the default for local development and tests.

These generated database files must remain local and are excluded from the Git submission.

## Human-in-the-Loop Review

CareerCompass AI includes human review for consequential guided workflows.

Supported review decisions include:

- **Approve:** Accept the proposed output.
- **Reject:** Decline the proposed output.
- **Revise:** Provide additional feedback and request another version.

LangGraph can pause execution when human approval is required.

The backend returns an approval payload containing the relevant workflow information and draft output. The frontend presents the review interaction, and the backend resumes the checkpointed workflow after receiving the user's decision.

Revision counts and workflow step limits are enforced to prevent uncontrolled execution.

Ordinary informational conversations do not require approval.

## Security and Responsible AI

Security is incorporated into the backend architecture.

### Authentication

- Passwords are stored as salted scrypt hashes.
- Browser sessions use opaque HttpOnly cookies.
- CSRF protection is applied to protected state-changing requests.
- Conversation access is scoped to the authenticated user.
- Account deletion requires password re-authentication.

### API Protection

The backend implements:
- Request body-size limits.
- Workflow argument size, depth, and count limits.
- Per-user rate limiting.
- Daily usage and estimated-token quotas.
- Model selection validation through an allowlist.
- Configurable graph execution limits.
- Revision limits.
- Request timeouts and bounded external-tool execution.

### Security Headers

The application applies defensive HTTP response headers, including:

- `X-Content-Type-Options`
- `X-Frame-Options`
- `Content-Security-Policy`
- `Referrer-Policy`
- `Strict-Transport-Security` in production.

CORS is restricted to configured frontend origins.

Interactive API documentation and OpenAPI endpoints are disabled in production.

### AI-Specific Protections

The application also documents and implements:
- Prompt-injection screening for user input and retrieved documents.
- Tool allowlists.
- Citation grounding against retrieved sources.
- Bounded workflow execution.
- Human approval for consequential guided outputs.

### Account Deletion

Authenticated users can delete their accounts from Settings.

Deletion removes the user's:
- Account record.
- Conversations and messages.
- Associated LangGraph checkpoints.
- Sessions.
- Daily usage records.

The session cookie is cleared after successful deletion.

Account deletion cannot be reversed.

## Project Structure

The repository is organised into separate backend and frontend applications.

```text
CareerCompass-AI/
│
├── backend/
│   ├── career_compass/
│   │   ├── agent/
│   │   ├── auth/
│   │   ├── config/
│   │   ├── db/
│   │   ├── memory/
│   │   ├── rag/
│   │   ├── schemas/
│   │   ├── tools/
│   │   ├── main.py
│   │   └── ...
│   │
│   ├── data/
│   │   ├── knowledge_base/
│   │   └── vector_store/
│   │
│   ├── tests/
│   ├── .env.example
│   └── pyproject.toml
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── ...
│
└── README.md
```

The directory tree is representative; individual module names may evolve as the project develops.

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Node.js 20.19 or newer, or 22.12 or newer
- npm
- An OpenAI API key for live model responses

The backend health endpoint can run without an OpenAI API key. Live AI generation requires a valid key.

## Installation and Setup

Clone the repository:

```bash
git clone https://github.com/allennakalema06-web/career-compass-ai.git
cd career-compass-ai
```

### 1. Backend Setup

Open a terminal and navigate to the backend:

```powershell
cd backend
```

Create the environment file:

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

Edit `backend/.env` and configure your OpenAI API key.

Install dependencies:

```powershell
uv sync --locked --extra dev
```

### 2. Frontend Setup

Open a second terminal from the repository root:

```powershell
cd frontend
npm ci
```

## Environment Configuration

Backend configuration is provided through `backend/.env`.

At minimum, configure:

```env
OPENAI_API_KEY=your_openai_api_key
```

Other configurable settings include:

- Application environment.
- Database and checkpoint paths.
- Frontend allowed origins.
- Default model and model allowlist.
- Request and generation limits.
- Rate limits and daily quotas.
- Workflow step and revision limits.
- External-tool timeouts and concurrency settings.

Refer to `backend/.env.example` for the complete configuration options.

Never commit `.env` files, API keys, session secrets, or other private credentials.

## Running the Application

### Start the Backend

From the `backend/` directory:

```powershell
uv run uvicorn career_compass.main:app --reload --host 127.0.0.1 --port 8000
```

Backend address:

```text
http://127.0.0.1:8000
```

Health endpoint:

```text
http://127.0.0.1:8000/health
```

The application database and LangGraph checkpoint database are initialised during application startup.

### Start the Frontend

From the `frontend/` directory, in a separate terminal:

```powershell
npm run dev -- --host 127.0.0.1
```

Frontend address:

```text
http://127.0.0.1:5173
```

The frontend API client uses the same hostname on port 8000 by default.

If the backend runs at another address, configure `VITE_API_BASE` in the frontend environment.

Configure `FRONTEND_ORIGINS` in `backend/.env` if the browser origin differs from the local defaults.

On first launch, create an account through the sign-in screen.

## API Overview

The FastAPI backend exposes endpoints for authentication, conversations, AI workflows, usage statistics, and account management.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Backend health check |
| POST | `/api/chat` | Submit a chat request |
| POST | `/api/chat/stream` | Stream an AI response |
| POST | `/api/approve` | Approve, reject, or revise a workflow |
| GET | `/api/conversations` | List conversations |
| GET | `/api/conversations/{id}` | Retrieve conversation details |
| PATCH | `/api/conversations/{id}` | Rename a conversation |
| DELETE | `/api/conversations/{id}` | Delete a conversation |
| GET | `/api/conversations/{id}/messages` | Retrieve conversation messages |
| GET | `/api/models` | Retrieve available model choices |
| GET | `/api/token-usage` | Retrieve token usage |
| GET | `/api/dashboard/stats` | Retrieve dashboard statistics |
| DELETE | `/api/account` | Delete an authenticated account |

Additional authentication routes are registered through the authentication router.

## Testing and Verification

The project includes backend, frontend, static-analysis, and browser-based testing.

### Backend Tests

From `backend/`:

```powershell
uv run pytest
```

Run Python linting:

```powershell
uv run ruff check .
```

### Frontend Tests

From `frontend/`:

```powershell
npm test
```

Run the production build:

```powershell
npm run build
```

Run TypeScript checks:

```powershell
npx tsc --noEmit
```

### Browser Tests

Run Playwright tests:

```powershell
npm exec -- playwright test
```

If browser binaries are not installed:

```powershell
npx playwright install
```

Live acceptance tests require explicit configuration and live model calls:

```text
CAREERCOMPASS_LIVE_ACCEPTANCE=1
```

### Latest Recorded Verification

The following results were recorded for the current project version:

| Verification | Result |
|---|---|
| Backend automated tests | 183 passed |
| Ruff | All checks passed |
| Frontend tests | 24 passed |
| TypeScript checks | Passed |
| Frontend production build | Passed |

The live acceptance test suite was not included in the recorded smoke-test run because it requires explicit configuration and live model calls.

## Limitations and Future Improvements

The project has several known limitations that are documented for transparency.

### Current Limitations

- Password reset is not implemented.
- Email verification is not implemented.
- Public self-registration is enabled.
- Rate limiting and daily usage reservations use SQLite and are designed for a single-host deployment.
- Distributed rate limiting is required before horizontal multi-host deployment.
- Browser voice input depends on Web Speech API support.
- Firefox and other unsupported browsers may not provide voice recognition.
- ChromaDB has reported security advisories affecting certain network-facing configurations. The application uses an embedded local persistent client without the affected HTTP-server, multi-tenancy, or RBAC configuration. The dependency is monitored for compatible security fixes.

### Potential Future Improvements

- Email verification and secure password recovery.
- Distributed rate limiting for multi-instance deployment.
- Expanded career knowledge coverage.
- More comprehensive RAG evaluation and benchmarking.
- Improved observability of agent execution and retrieval quality.
- Additional integrations with trusted external career information sources.
- More extensive live acceptance and multi-user testing.

## Responsible Use

CareerCompass AI provides career exploration and learning guidance. Its outputs should support, not replace, independent research, professional judgement, or direct verification of job requirements and learning resources.

Users should review AI-generated recommendations before relying on them for important career decisions.

## Project Status

CareerCompass AI is an actively developed AI career exploration and planning application.

The project demonstrates the integration of backend API development, AI agent orchestration, retrieval-augmented generation, conversational persistence, human-in-the-loop workflows, and frontend application development.

---

**Built with Python, FastAPI, React, LangGraph, and OpenAI.**