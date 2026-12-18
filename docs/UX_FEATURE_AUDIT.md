# CareerCompass AI — UX Feature Audit

**Date:** 2026/December
**Project:** CareerCompass AI  

---

## 1. Features Already Implemented (Pre-Audit)

The following UX features existed before this audit cycle:

| Feature | Description | Location |
|---|---|---|
| Agent chat interface | Conversational UI with user/assistant message bubbles | `frontend/src/pages/Chat.tsx` |
| Human-in-the-loop approval | Approve/Reject/Revise dialog with revision notes | `frontend/src/pages/Chat.tsx` |
| Conversation history | List of past conversations with timestamps | `frontend/src/pages/History.tsx` |
| Job analysis form | Paste job description, get structured analysis | `frontend/src/pages/JobAnalysis.tsx` |
| Skills gap analysis | Target role + current skills → gap report | `frontend/src/pages/SkillsGap.tsx` |
| Learning roadmap | Role + hours/week → milestone roadmap | `frontend/src/pages/Roadmap.tsx` |
| Settings page | Developer configuration (model, temperature, max tokens) | `frontend/src/pages/Settings.tsx` |
| Landing page | Marketing page with feature overview | `frontend/src/pages/Landing.tsx` |
| Navigation | Persistent navbar with links to all sections | `frontend/src/components/Navbar.tsx` |
| Backend chat API | POST `/api/chat` with LangGraph agent | `backend/src/career_compass/main.py` |
| Approval API | POST `/api/approve` with resume/Command | `backend/src/career_compass/main.py` |
| Conversation CRUD | List conversations, get messages, delete | `backend/src/career_compass/main.py` |
| Token usage tracking | GET `/api/token-usage` with cost summary | `backend/src/career_compass/main.py` |
| Offline demo mode | Clearly-labelled static responses when no API key | `backend/src/career_compass/agent/graph.py` |

---

## 2. Features Added (This Audit Cycle)

### 2.1 Conversation Restoration After Refresh

| Feature | Description | Location |
|---|---|---|
| Active conversation persistence | Conversation ID saved to localStorage | `frontend/src/pages/Chat.tsx` |
| Restore on mount | Chat page fetches conversation + messages on load | `frontend/src/pages/Chat.tsx` |
| Graceful degradation | Invalid/deleted conversation IDs start fresh conversation | `frontend/src/pages/Chat.tsx` |
| No duplicate messages | Messages fetched once on restore, not re-appended | `frontend/src/pages/Chat.tsx` |
| Backend conversation metadata | GET `/api/conversations/{id}` returns title/timestamps | `backend/src/career_compass/main.py` |

### 2.2 Chat Message Actions

| Feature | Description | Location |
|---|---|---|
| Copy user prompt | Copy button on hover over user messages | `frontend/src/components/MessageBubble.tsx` |
| Copy AI response | Copy button on hover over assistant messages | `frontend/src/components/MessageBubble.tsx` |
| Regenerate AI response | Refresh icon on last assistant message | `frontend/src/components/MessageBubble.tsx` |
| Edit & resend user prompt | Edit icon opens message content in input box | `frontend/src/components/MessageBubble.tsx` |
| Retry failed generation | Refresh icon re-sends the preceding user message | `frontend/src/components/MessageBubble.tsx` |
| Like/dislike AI response | Thumbs up/down in actions menu | `frontend/src/components/MessageBubble.tsx` |
| Delete conversation | Trash icon with confirmation dialog | `frontend/src/components/MessageBubble.tsx` |
| Copy success feedback | Toast notification "Copied to clipboard" | `frontend/src/components/CopyToast.tsx` |

### 2.3 Audio and Voice

| Feature | Description | Location | Notes |
|---|---|---|---|
| Voice input (STT) | MediaRecorder + Web Speech API for microphone recording and transcription | `frontend/src/components/VoiceRecorder.tsx` | Browser-native; permission handling included |
| Recording indicator | Visual indicator + duration counter while recording | `frontend/src/components/VoiceRecorder.tsx` | Red background + elapsed time |
| Stop/cancel recording | Stop button ends recording and recognition | `frontend/src/components/VoiceRecorder.tsx` | Stops both MediaRecorder and SpeechRecognition |
| Transcript review dialog | Dedicated dialog to edit/accept/discard transcript before sending | `frontend/src/pages/Chat.tsx` | Never auto-submits |
| Editable transcript | Transcript can be edited in review dialog before accepting | `frontend/src/pages/Chat.tsx` | User control before submission |
| Browser unsupported | Graceful fallback with error message | `frontend/src/components/VoiceRecorder.tsx` | Shows "not supported" state |
| Microphone denied | Error message when permission denied | `frontend/src/components/VoiceRecorder.tsx` | Catches `not-allowed` error |
| Text-to-speech | Browser speechSynthesis for AI response playback | `frontend/src/components/TTSBar.tsx` | Play/stop controls |
| TTS unavailable | No UI shown when speechSynthesis unavailable | `frontend/src/components/TTSBar.tsx` | Graceful degradation |
| Audio optional | Text input always available; voice is additive | `frontend/src/pages/Chat.tsx` | Voice never blocks text interaction |

**Audio provider note:** Uses browser-native Web Speech API (`speechSynthesis` for TTS, `SpeechRecognition` for STT). No external API keys required or exposed in frontend code. All speech is browser-generated; no external speech provider is used. External provider abstraction documented as intentionally deferred (see Phase 7).

### 2.4 Streaming AI Responses

| Feature | Description | Location |
|---|---|---|
| Streaming responses | SSE endpoint streams LLM tokens as generated | `backend/src/career_compass/main.py` (`/api/chat/stream`) |
| Stop generation | Stop button aborts the stream via AbortController | `frontend/src/pages/Chat.tsx` |
| Loading state | "Agent is thinking…" with spinner during generation | `frontend/src/pages/Chat.tsx` |
| Auto-scroll | Scrolls to bottom on new messages | `frontend/src/pages/Chat.tsx` |
| Progressive Markdown | Markdown renders progressively as tokens arrive | `frontend/src/components/MarkdownRenderer.tsx` |
| Streaming cursor | Blinking cursor indicator during token streaming | `frontend/src/components/MarkdownRenderer.tsx` |
| Incomplete Markdown handling | Unclosed fences/tables treated as text until complete | `frontend/src/components/MarkdownRenderer.tsx` |

### 2.5 Markdown, Code, and Citations

| Feature | Description | Location |
|---|---|---|
| Markdown rendering | react-markdown with remark-gfm (tables, lists, etc.) | `frontend/src/components/MarkdownRenderer.tsx` |
| Code syntax highlighting | rehype-highlight with language-specific wrappers | `frontend/src/components/MarkdownRenderer.tsx` |
| Source citations | RAG retrieval citations shown as bracketed numbers [1], [2] | `backend/src/career_compass/rag/retriever.py` + `frontend/src/components/MessageBubble.tsx` |
| Expandable long responses | CSS max-width with natural wrapping | `frontend/src/components/MessageBubble.tsx` |
| Copy returns raw text | Copy buttons return message.content (not rendered HTML) | `frontend/src/components/MessageBubble.tsx` |

### 2.6 Conversation Search

| Feature | Description | Location |
|---|---|---|
| Title search | Filter conversations by title as user types | `frontend/src/pages/History.tsx` |
| Clear search | X button to clear search and show all | `frontend/src/pages/History.tsx` |
| Empty state | "No conversations match your search" when no results | `frontend/src/pages/History.tsx` |
| Backend search | `GET /api/conversations?search=<term>` filters by title | `backend/src/career_compass/main.py` |

### 2.7 Export and Save Results

| Feature | Description | Location |
|---|---|---|
| Export Markdown | Download conversation as `.md` with titles, timestamps, formatting | `frontend/src/lib/api.ts` (`exportConversationAsMarkdown`) |
| Export JSON | Download conversation as `.json` with full structure | `frontend/src/lib/api.ts` (`exportConversationAsJson`) |
| Chat page export | Export buttons in chat header (Markdown + JSON) | `frontend/src/pages/Chat.tsx` |
| History page export | Export buttons next to each conversation | `frontend/src/pages/History.tsx` |
| Safe filenames | Sanitized filenames based on conversation title | `frontend/src/lib/api.ts` |

### 2.8 Model Selection

| Feature | Description | Location |
|---|---|---|
| Model allowlist | Backend-administered list of supported models | `backend/src/career_compass/main.py` (`GET /api/models`) |
| Model dropdown | Controlled select in Settings (not free-text) | `frontend/src/pages/Settings.tsx` |
| Model persistence | Selection saved to localStorage | `frontend/src/pages/Settings.tsx` |
| Model propagation | Selected model sent with every chat request | `frontend/src/lib/api.ts` + `backend/src/career_compass/agent/graph.py` |
| Per-request model | LLM instantiated with requested model per request | `backend/src/career_compass/agent/graph.py` (`get_llm()`) |

### 2.9 Personalisation and Accessibility

| Feature | Description | Location |
|---|---|---|
| Dark/light themes | Theme toggle with localStorage persistence | `frontend/src/context/ThemeContext.tsx` + `frontend/src/components/ThemeToggle.tsx` |
| Persistent theme | Theme saved to localStorage, restored on reload | `frontend/src/context/ThemeContext.tsx` |
| System preference | Falls back to `prefers-color-scheme: dark` if no saved theme | `frontend/src/context/ThemeContext.tsx` |
| Keyboard navigation | Standard HTML buttons/inputs with focus indicators | All components |
| Accessible labels | aria-label on all icon buttons | All components |
| Responsive layout | Max-width container, mobile-friendly padding | `frontend/src/pages/Chat.tsx` |
| Developer settings separate | Settings page isolated from daily UX | `frontend/src/pages/Settings.tsx` |

---

## 3. Features Unavailable and Why

| Feature | Status | Reason |
|---|---|---|
| External TTS provider | Not implemented | No external speech API keys configured; browser speechSynthesis used instead |
| External STT provider | Not implemented | Browser SpeechRecognition used instead |
| External speech provider abstraction | Intentionally deferred | Would add disproportionate complexity without credentials to test; browser-native speech is the default and documented |
| PDF export | Not implemented | No PDF generation library verified; Markdown/JSON export available instead |
| Conversation message content search | Not implemented | History searches titles only; message content search would require loading excessive data |
| Multi-model dynamic discovery | Not implemented | Provider cannot enumerate models without API key; allowlist used instead |
| User authentication | Not implemented | Documented limitation; M4 deferred for v1 |
| Feedback loop (ratings → improvement) | Not implemented | Like/dislike UI present but not connected to improvement pipeline |

---

## 4. Tests Performed

### Backend (pytest)
**139 tests, 139 passed, 0 failed.**

| Test File | Tests |
|---|---|
| `tests/test_security.py` | 5 tests — safe input, instruction override, jailbreak, code injection, sanitization |
| `tests/test_tools.py` | Tool input/output schemas, evidence grounding, skills-gap and roadmap provenance |
| `tests/test_cost_tracker.py` | Token counting, empty text, and cost estimation |
| `tests/test_memory.py` | Conversation, message, preference, and deletion behavior |
| `tests/test_agent.py` | Graph compilation, routing, chaining, malformed output, and security guards |
| `tests/test_workflows.py` | End-to-end approval, persistence, quotas, streaming, and account isolation |
| `tests/test_phase5_security.py` | Security headers, account/conversation deletion, CORS and production startup |
| `tests/test_prompt_security.py` | Prompt-injection envelopes and server tool allowlisting |

**Command:** `cd backend && uv run pytest tests/`

### Frontend (Vitest)
**5 tests, 5 passed, 0 failed.**

| Test File | Tests |
|---|---|
| `src/components/__tests__/MarkdownRenderer.test.tsx` | 5 tests — markdown heading, code blocks, tables, empty content, null content |

**Command:** `cd frontend && npx vitest run`

### Browser Automation (Playwright)
**5 tests, 5 passed, 0 failed.**

| Test | Status |
|---|---|
| Application startup and navigation | Passed |
| Sending a message through the chat interface | Passed |
| Copy prompt to clipboard | Passed |
| Dark/light theme toggle | Passed |
| Delete conversation with confirmation | Passed |

**Command:** `cd frontend && npx playwright test --project chromium`

### Lint and Type Checks
| Check | Command | Result |
|---|---|---|
| Backend lint | `cd backend && uv run ruff check .` | All checks passed |
| Frontend TypeScript | `cd frontend && npx tsc --noEmit` | No errors |
| Frontend build | `cd frontend && npm run build` | Succeeds |

---

## 5. Manual Verification Instructions

### Prerequisites
- Backend running: `cd backend && uv run uvicorn career_compass.main:app --port 8000`
- Frontend running: `cd frontend && npm run dev` (http://localhost:5173)

### Verification Steps

1. **Basic chat:** Open http://localhost:5173/chat, type a message, send. Verify response appears.
2. **Conversation restoration:** Refresh the page. Verify conversation and messages are restored.
3. **Streaming:** Verify "Agent is thinking…" appears, then response streams with Markdown cursor. Click "Stop" to abort.
4. **Copy:** Hover over any message, click copy icon. Verify "Copied to clipboard" toast.
5. **Regenerate:** On the last assistant message, click refresh icon. Verify new response generated.
6. **Edit:** Click edit icon on any assistant message, content goes to input box. Modify and send.
7. **Retry:** Click retry icon to re-send the preceding user message.
8. **Like/dislike:** Click "More actions" on any assistant message, select Like or Dislike.
9. **Delete conversation:** Click "More actions" → "Delete conversation", confirm in dialog.
10. **Voice input:** Click microphone icon, allow permission, speak. Verify transcript appears in review dialog (not auto-submitted).
11. **Transcript review:** Edit transcript in dialog, click "Accept & send to composer" or "Discard".
12. **TTS:** Click speaker icon in header to enable, then click play on any assistant response. Verify audio plays.
13. **Theme:** Click theme toggle (sun/moon icon) in header. Verify theme switches and persists on refresh.
14. **Approval:** Send a message that triggers a tool (e.g. "analyze this job: ..."). Verify approval dialog appears. Click Approve/Reject/Revise.
15. **Export:** Click export buttons (Markdown/JSON) in chat header or History page. Verify file downloads.
16. **Model selection:** Go to Settings, select different model from dropdown. Verify it persists.
17. **Conversation search:** Go to History, type in search box. Verify results filter.
18. **Error handling:** Disconnect backend, verify error message displayed.
19. **Mobile:** Resize browser to mobile width. Verify layout adapts.

---

## 6. Remaining Limitations

| Limitation | Status | Details |
|---|---|---|
| Conversation message content search | Intentionally deferred | History searches titles only; message content search would require loading excessive data |
| PDF export | Intentionally deferred | No PDF generation library verified; Markdown/JSON export available |
| External speech provider abstraction | Intentionally deferred | Browser-native Web Speech API is the default; external provider not configured or tested |
| User authentication | Not implemented | Documented limitation; M4 deferred for v1 |
| Feedback loop (ratings → improvement) | Not implemented | Like/dislike UI present but not connected to improvement pipeline |

---

## 7. Implementation Files Changed

### New Files
- `frontend/src/components/MarkdownRenderer.tsx` — Markdown + code highlighting + streaming cursor
- `frontend/src/components/MessageBubble.tsx` — Message with actions menu
- `frontend/src/components/VoiceRecorder.tsx` — Voice recording + STT (transcript-ready callback)
- `frontend/src/components/TTSBar.tsx` — Text-to-speech playback
- `frontend/src/components/ThemeToggle.tsx` — Dark/light theme switch
- `frontend/src/components/CopyToast.tsx` — Copy feedback toast
- `frontend/src/context/ThemeContext.tsx` — Theme context provider
- `frontend/src/components/__tests__/MarkdownRenderer.test.tsx` — Frontend tests
- `frontend/src/test/setup.ts` — Vitest setup
- `frontend/src/tests/smoke.test.ts` — Playwright smoke tests
- `frontend/playwright.config.ts` — Playwright configuration
- `docs/architecture.md` — Architecture documentation
- `docs/UX_FEATURE_AUDIT.md` — This document
- `docs/FINAL_RELEASE_READINESS.md` — Release readiness documentation

### Modified Files
- `frontend/src/pages/Chat.tsx` — Conversation restore, streaming, voice review dialog, export, model selection
- `frontend/src/lib/api.ts` — Streaming, delete, search, models, export helpers
- `frontend/src/types/index.ts` — StreamEvent, feedback, editing fields
- `frontend/src/App.tsx` — Wrapped with ThemeProvider
- `frontend/src/pages/History.tsx` — Search, export buttons
- `frontend/src/pages/Settings.tsx` — Model dropdown, provider info
- `frontend/src/index.css` — Added dark theme CSS variables
- `frontend/vite.config.ts` — Added test configuration
- `frontend/package.json` — Added react-markdown, remark-gfm, rehype-highlight, @playwright/test
- `backend/src/career_compass/main.py` — SSE streaming, delete, conversation metadata, models, search, model param
- `backend/src/career_compass/agent/graph.py` — stream_draft_tokens, get_llm, model per-request, exported nodes
- `backend/src/career_compass/agent/state.py` — Added model field to AgentState
- `backend/src/career_compass/schemas/api.py` — Added model field to ChatRequest
- `README.md` — Updated with new features
- `SPRINT3_INITIAL_AUDIT.md` — Updated implementation status

---

**End of audit.**