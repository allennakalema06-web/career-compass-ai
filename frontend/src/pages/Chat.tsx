import { useState, useEffect, useCallback, useRef } from "react";
import { Navbar } from "@/components/Navbar";
import {
  api,
  exportConversationAsMarkdown,
  exportConversationAsJson,
} from "@/lib/api";
import type {
  ChatMessage,
  ChatResponse,
  ApproveRequest,
  StreamEvent,
} from "@/types";
import { MessageBubble } from "@/components/MessageBubble";
import { VoiceRecorder } from "@/components/VoiceRecorder";
import { TTSBar } from "@/components/TTSBar";
import { ThemeToggle } from "@/components/ThemeToggle";
import { CopyToast } from "@/components/CopyToast";
import { ArrowRight, Download, MessageCircle, Plus, Volume2, Loader2 } from "lucide-react";
import { useSearchParams } from "react-router-dom";

const ACTIVE_CONVERSATION_KEY = "career-compass-active-conversation";

export function generateConversationTitle(firstMessage: string): string {
  const trimmed = firstMessage.trim();
  if (!trimmed) return "New Conversation";
  const maxLen = 60;
  if (trimmed.length <= maxLen) return trimmed;
  const cut = trimmed.slice(0, maxLen);
  const lastSpace = cut.lastIndexOf(" ");
  return lastSpace > 0 ? cut.slice(0, lastSpace) + "…" : cut.slice(0, maxLen) + "…";
}

function ChatContent() {
  const [conversationId, setConversationId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationTitle, setConversationTitle] = useState<string>(
    "New Conversation"
  );
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [stopStream, setStopStream] = useState(false);
  const [approvalPending, setApprovalPending] = useState(false);
  const [approvalPayload, setApprovalPayload] = useState<Record<string, unknown> | null>(
    null
  );
  const [approvalWorkflowId, setApprovalWorkflowId] = useState("");
  const [revisionNotes, setRevisionNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [copyToast, setCopyToast] = useState<{ message: string; visible: boolean }>({
    message: "",
    visible: false,
  });
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [ttsText, setTtsText] = useState("");
  const abortControllerRef = useRef<AbortController | null>(null);
  const lastInsertedTranscriptRef = useRef("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const restoredRef = useRef(false);
  const activeRestoreRef = useRef<string | null>(null);

const [searchParams, setSearchParams] = useSearchParams();
const urlConversationId = searchParams.get("conversationId");

  const appendMessage = useCallback((msg: ChatMessage) => {
    setMessages((prev) => [...prev, msg]);
  }, []);

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const EXAMPLE_PROMPTS = [
    "What skills do I need to become a software engineer?",
    "Help me choose a career path based on my interests.",
    "How can I prepare for my first technical interview?",
    "What skills am I missing for this job?",
    "Create a learning roadmap for becoming a data analyst.",
    "How can I build a portfolio with no professional experience?",
  ];

  useEffect(() => {
    if (sending || approvalPending) {
      scrollToBottom();
    }
  }, [sending, approvalPending, scrollToBottom]);

  const startNewConversation = useCallback(() => {
    // Supersede any in-flight conversation restoration so a late-restoring
    // conversation cannot re-navigate / re-restore over a brand new one.
    activeRestoreRef.current = null;
    setConversationId("");
    setConversationTitle("New Conversation");
    setMessages([]);
    setApprovalPending(false);
    setApprovalPayload(null);
    setApprovalWorkflowId("");
    setError(null);
    setRestoring(false);
    localStorage.removeItem(ACTIVE_CONVERSATION_KEY);
    setSearchParams({}, { replace: true });
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
  }, []);

  const restoreConversation = useCallback(
    async (id: string) => {
      activeRestoreRef.current = id;
      setRestoring(true);
      setError(null);
      try {
        const conv = await api.getConversation(id);
        if (activeRestoreRef.current !== id) return;
        setConversationId(conv.id);
        setConversationTitle(conv.title || "New Conversation");
        localStorage.setItem(ACTIVE_CONVERSATION_KEY, conv.id);
        setSearchParams({ conversationId: conv.id }, { replace: true });

        const msgs = await api.getMessages(conv.id);
        if (activeRestoreRef.current !== id) return;
        setMessages(
          msgs.map((m) => ({
            id: m.id,
            role: m.role as "user" | "assistant" | "system",
            content: m.content,
            created_at: m.created_at,
          }))
        );
      } catch (err) {
        if (activeRestoreRef.current !== id) return;
        const msg =
          err instanceof Error ? err.message : "Failed to restore conversation";
        setError(msg);
        startNewConversation();
      } finally {
        setRestoring(false);
      }
    },
    [startNewConversation]
  );

  useEffect(() => {
    if (restoredRef.current) return;
    restoredRef.current = true;

    const savedId = localStorage.getItem(ACTIVE_CONVERSATION_KEY);
    if (savedId) {
      restoreConversation(savedId);
    } else if (!urlConversationId) {
      setSearchParams({}, { replace: true });
    }
  }, [restoreConversation, setSearchParams, urlConversationId]);

  // Handle URL param conversationId for navigation from history/dashboard
  useEffect(() => {
    if (urlConversationId && conversationId !== urlConversationId) {
      restoreConversation(urlConversationId);
    }
  }, [urlConversationId, restoreConversation, conversationId]);


  const handleCopy = useCallback((text: string) => {
    navigator.clipboard.writeText(text);
    setCopyToast({ message: "Copied to clipboard", visible: true });
  }, []);

  const handleReadAloud = useCallback((text: string) => {
    setTtsText(text);
    setTtsEnabled(true);
  }, []);

  const handleFeedback = useCallback((messageId: string, feedback: "like" | "dislike") => {
    setMessages((prev) =>
      prev.map((m) =>
        m.id === messageId ? { ...m, feedback } : m
      )
    );
  }, []);

  const handleEdit = useCallback((message: ChatMessage) => {
    setInput(message.content);
    const idx = messages.findIndex((m) => m.id === message.id);
    setMessages((prev) => prev.slice(0, idx + 1));
  }, [messages]);

  const sendRegular = useCallback(async (text: string) => {
    try {
      const res: ChatResponse = await api.chat(
        text,
        conversationId || undefined,
        localStorage.getItem("career-compass-model") || "gpt-4o-mini"
      );
      setConversationId(res.conversation_id);
      if (conversationTitle === "New Conversation") {
        const newTitle = generateConversationTitle(text);
        setConversationTitle(newTitle);
        api.updateConversation(res.conversation_id, newTitle).catch(() => {
          // Title persistence is best-effort; a failure must not break chat.
        });
      }
      localStorage.setItem(ACTIVE_CONVERSATION_KEY, res.conversation_id);

      const assistantMsg: ChatMessage = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: res.response,
        tool_calls: res.tool_calls,
        demo_mode: (res.approval_payload as any)?.demo_mode,
      };
      appendMessage(assistantMsg);

      if (res.approval_required && res.approval_payload) {
        setApprovalPending(true);
        setApprovalPayload(res.approval_payload);
        setApprovalWorkflowId(res.workflow_id);
      } else if (res.response) {
        setApprovalPending(false);
        setApprovalPayload(null);
        setApprovalWorkflowId("");
        setTtsEnabled(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setSending(false);
    }
  }, [conversationId, conversationTitle, appendMessage]);

  const sendStreaming = useCallback((text: string) => {
    abortControllerRef.current = new AbortController();
    let fullText = "";
    let convId = conversationId;

    const controller = api.streamChat(
      text,
      conversationId || undefined,
      localStorage.getItem("career-compass-model") || "gpt-4o-mini",
      (event: StreamEvent) => {
        if (event.type === "token" && event.content) {
          fullText += event.content;
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last?.role === "assistant" && last.streaming) {
              return [
                ...prev.slice(0, -1),
                { ...last, content: fullText },
              ];
            }
            return [
              ...prev,
              {
                id: crypto.randomUUID(),
                role: "assistant",
                content: fullText,
                streaming: true,
              },
            ];
          });
        } else if (event.type === "complete") {
          convId = event.conversation_id || conversationId;
          setConversationId(convId);
          if (conversationTitle === "New Conversation") {
            const newTitle = generateConversationTitle(text);
            setConversationTitle(newTitle);
            api.updateConversation(convId, newTitle).catch(() => {
              // Title persistence is best-effort.
            });
          }
          localStorage.setItem(ACTIVE_CONVERSATION_KEY, convId);
          setSending(false);
          setStopStream(false);
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last?.role === "assistant" && last.streaming) {
              return [
                ...prev.slice(0, -1),
                {
                  ...last,
                  content: event.content || last.content,
                  streaming: false,
                  tool_calls: event.tool_calls,
                },
              ];
            }
            if (!event.content) return prev;
            return [...prev, {
              id: crypto.randomUUID(),
              role: "assistant",
              content: event.content,
              tool_calls: event.tool_calls,
            }];
          });
          if (event.status === "approval_pending" && event.approval_payload && event.workflow_id) {
            setApprovalPending(true);
            setApprovalPayload(event.approval_payload);
            setApprovalWorkflowId(event.workflow_id);
          } else if (event.content) {
            setApprovalPending(false);
            setApprovalPayload(null);
            setApprovalWorkflowId("");
            setTtsEnabled(true);
          }
        } else if (event.type === "error") {
          setError(event.error || event.content || "Streaming failed");
          setSending(false);
          setStopStream(false);
        }
      },
      () => {}
    );

    abortControllerRef.current = controller;
  }, [conversationId, conversationTitle, appendMessage]);

  const sendMessageText = useCallback(
    (text: string, useStream = true) => {
      if (!text.trim()) return;
      setError(null);
      setStopStream(false);

      const userMsg: ChatMessage = {
        id: crypto.randomUUID(),
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      };
      appendMessage(userMsg);
      setSending(true);

      if (useStream) {
        sendStreaming(text);
      } else {
        sendRegular(text);
      }
    },
    [appendMessage, sendStreaming, sendRegular]
  );

  const handleRetry = useCallback((message: ChatMessage) => {
    const idx = messages.findIndex((m) => m.id === message.id);
    let userMsgIdx = -1;
    for (let i = idx - 1; i >= 0; i--) {
      if (messages[i].role === "user") {
        userMsgIdx = i;
        break;
      }
    }
    if (userMsgIdx === -1) return;
    const userMessage = messages[userMsgIdx].content;
    setMessages((prev) => prev.slice(0, userMsgIdx + 1));
    sendMessageText(userMessage);
  }, [messages, sendMessageText]);

  const handleSend = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault();
      sendMessageText(input, true);
      setInput("");
    },
    [input, sendMessageText]
  );

  const handleStop = useCallback(() => {
    setStopStream(true);
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setSending(false);
  }, []);

  const handleApprove = async (decision: "approve" | "reject" | "revise") => {
    if (!conversationId || !approvalWorkflowId) return;
    setSending(true);
    setError(null);
    try {
      const body: ApproveRequest = {
        conversation_id: conversationId,
        workflow_id: approvalWorkflowId,
        decision,
        ...(decision === "revise" && { revision_notes: revisionNotes || undefined }),
      };
      const res = await api.approve(body);
      setMessages((prev) => {
        const lastIndex = prev.length - 1;
        const last = prev[lastIndex];
        if (last?.role === "assistant") {
          return [
            ...prev.slice(0, lastIndex),
            { ...last, content: res.response || last.content, streaming: false },
          ];
        }
        if (!res.response) return prev;
        return [...prev, { id: crypto.randomUUID(), role: "assistant", content: res.response }];
      });
      setConversationId(res.conversation_id);
      localStorage.setItem(ACTIVE_CONVERSATION_KEY, res.conversation_id);
      if (res.status === "approval_pending") {
        setApprovalPending(true);
        setApprovalPayload(res.approval_payload);
        setApprovalWorkflowId(res.workflow_id);
      } else if (res.status === "approved" || res.status === "rejected") {
        setApprovalPending(false);
        setApprovalPayload(null);
        setApprovalWorkflowId("");
        setRevisionNotes("");
        setTtsEnabled(res.status === "approved");
      }
      setSending(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
      setSending(false);
    }
  };

  const handleDeleteConversation = useCallback(async (cid: string) => {
    if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
    try {
      await api.deleteConversation(cid);
      localStorage.removeItem(ACTIVE_CONVERSATION_KEY);
      if (cid === conversationId) {
        startNewConversation();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete conversation");
    }
  }, [conversationId, startNewConversation]);

  useEffect(() => {
    api.health()
      .then(() => {})
      .catch(() =>
        setError("Backend is not reachable. Start the FastAPI server.")
      );
  }, []);

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex-1">
        <div className="flex items-center justify-between gap-2 mb-6">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary text-lg">
              <MessageCircle size={20} />
            </div>
            <h1 className="text-2xl font-bold text-cc-text">
              {conversationTitle}
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <button
              onClick={startNewConversation}
              className="btn btn-icon"
              title="New conversation"
              aria-label="New conversation"
            >
              <Plus size={20} />
            </button>
            <button
              onClick={() => setTtsEnabled((p) => !p)}
              className="btn btn-icon"
              title={ttsEnabled ? "Disable AI voice" : "Enable AI voice"}
              aria-label={ttsEnabled ? "Disable AI voice" : "Enable AI voice"}
            >
              <Volume2 size={20} />
            </button>
            {conversationId && messages.length > 0 && (
              <>
                <button
                  onClick={() =>
                    exportConversationAsMarkdown(
                      conversationId,
                      conversationTitle,
                      messages
                    )
                  }
                  className="btn btn-icon"
                  title="Export as Markdown"
                  aria-label="Export as Markdown"
                >
                  <Download size={20} />
                </button>
                <button
                  onClick={() =>
                    exportConversationAsJson(
                      conversationId,
                      conversationTitle,
                      messages
                    )
                  }
                  className="btn btn-icon"
                  title="Export as JSON"
                  aria-label="Export as JSON"
                >
                  <Download size={20} />
                </button>
              </>
            )}
          </div>
        </div>

        {restoring && (
          <div className="mb-4 rounded-xl border-cc-primary-light bg-cc-primary-light/50 p-4 text-cc-primary text-sm">
            Restoring conversation…
          </div>
        )}

        {error && (
          <div className="mb-6 rounded-xl border-cc-danger/20 bg-cc-danger/10 border-cc-danger/50 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        <div className="flex flex-col h-[60vh]">
          <div
            className="overflow-y-auto p-4 space-y-4 flex-1"
            ref={scrollRef}
          >
            {messages.length === 0 && !restoring && (
              <div className="flex flex-col items-center justify-center h-full text-cc-text-secondary">
                <p className="mb-6">Start a conversation by asking about careers, jobs, or learning.</p>
                <div className="flex flex-wrap justify-center gap-2">
                  {EXAMPLE_PROMPTS.map((prompt, i) => (
                    <button
                      key={i}
                      onClick={() => setInput(prompt)}
                      className="rounded-xl border border-cc-border bg-cc-surface px-4 py-2 text-sm text-cc-text hover:bg-cc-surface-hover hover:border-cc-primary transition-colors"
                      title={`Use example: ${prompt}`}
                      aria-label={`Example: ${prompt}`}
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, idx) => (
              <MessageBubble
                key={m.id}
                message={m}
                isLast={idx === messages.length - 1}
                onCopy={handleCopy}
                onReadAloud={handleReadAloud}
                onRegenerate={() => handleRetry(m)}
                onEdit={handleEdit}
                onRetry={handleRetry}
                onFeedback={handleFeedback}
                onDelete={handleDeleteConversation}
                conversationId={conversationId}
              />
            ))}
            {sending && !approvalPending && (
              <div className="flex gap-2">
                <div className="flex items-center gap-2 text-cc-text-secondary text-sm">
                  <Loader2 size={18} className="animate-spin" />
                  <span>Agent is thinking…</span>
                </div>
                {stopStream && (
                  <button
                    onClick={handleStop}
                    className="text-xs px-3 py-1.5 rounded bg-cc-danger/10 text-cc-danger hover:bg-cc-danger/20"
                  >
                    Stop
                  </button>
                )}
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {approvalPending && approvalPayload && (
            <div className="mb-4 rounded-xl border-2 border-cc-accent bg-cc-primary-light/50 p-6">
              <h3 className="font-semibold text-cc-primary mb-3">
                Human approval required
              </h3>
              <p className="text-cc-primary mb-4 text-sm">
                The agent has drafted a response. Review and approve, revise, or reject it.
              </p>
              <div className="flex gap-3">
                <button
                  onClick={() => handleApprove("approve")}
                  className="btn btn-primary"
                  disabled={sending}
                >
                  Approve
                </button>
                <button
                  onClick={() => handleApprove("reject")}
                  className="btn btn-secondary"
                  disabled={sending}
                >
                  Reject
                </button>
                <button
                  onClick={() => handleApprove("revise")}
                  className="btn btn-secondary"
                  disabled={sending}
                >
                  Revise
                </button>
              {approvalPending ? (
                  <div className="flex-1 pl-4">
                    <label className="block text-xs font-medium text-cc-text-secondary mb-1">
                      Revision notes
                    </label>
                    <input
                      className="input"
                      value={revisionNotes}
                      onChange={(e) => setRevisionNotes(e.target.value)}
                      placeholder="What should change?"
                    />
                  </div>
                ) : null}
              </div>
            </div>
          )}
        </div>

        {copyToast.visible && (
          <CopyToast
            message={copyToast.message}
            visible={copyToast.visible}
            onClose={() => setCopyToast({ message: "", visible: false })}
          />
        )}

        <form onSubmit={handleSend} className="border-t border-cc-border pt-4">
          <div className="flex gap-2">
            <VoiceRecorder
              onTranscriptReady={(transcript) => {
                if (transcript === lastInsertedTranscriptRef.current) return;
                lastInsertedTranscriptRef.current = transcript;
                setInput((prev) =>
                  prev ? `${prev} ${transcript}` : transcript
                );
              }}
              onError={(msg) => setError(msg)}
              disabled={sending || approvalPending}
            />
            <input
              className="input flex-1"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about careers, jobs, skills, or roadmaps…"
              disabled={sending || approvalPending}
            />
            <button
              type="submit"
              className={`btn ${
                sending || !input.trim() || approvalPending
                  ? "opacity-50 cursor-not-allowed"
                  : "btn-primary"
              }`}
              disabled={sending || !input.trim() || approvalPending}
            >
              <ArrowRight size={20} /> Send
            </button>
          </div>
          {sending && !approvalPending && (
            <p className="mt-2 text-xs text-cc-text-secondary">
              Agent is thinking…
            </p>
          )}
        </form>

        {ttsEnabled && ttsText && (
          <div className="mt-4">
            <TTSBar text={ttsText} enabled={ttsEnabled} />
          </div>
        )}
      </div>
    </div>
  );
}

export default function ChatPage() {
  return <ChatContent />;
}
