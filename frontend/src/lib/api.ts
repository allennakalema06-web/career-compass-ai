/// <reference types="vite/client" />

import type {
  ChatMessage,
  ChatResponse,
  Conversation,
  ApproveRequest,
  TokenUsage,
  StreamEvent,
  DashboardStats,
  UserSettings,
} from "@/types";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8001";
let csrfToken = "";

async function refreshCsrf(): Promise<string> {
  const res = await fetch(`${API_BASE}/api/auth/csrf`, { credentials: "include" });
  if (!res.ok) throw new Error("Unable to start a secure session.");
  const data = (await res.json()) as { csrf_token: string };
  csrfToken = data.csrf_token;
  return csrfToken;
}

export type GuidedWorkflow = "job_analysis" | "skills_gap" | "roadmap";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.method && options.method !== "GET" ? { "X-CSRF-Token": csrfToken } : {}),
      ...options.headers,
    },
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(body || `Request failed: ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  auth: {
    initialize: async () => {
      await refreshCsrf();
      try {
        return await request<{ username: string }>("/api/auth/me");
      } catch (error) {
        if (error instanceof Error && error.message.includes("401")) return null;
        // FastAPI returns JSON error bodies; a generic failure on /me means signed out.
        return null;
      }
    },
    login: async (username: string, password: string) => {
      await refreshCsrf();
      const result = await request<{ user: { username: string }; csrf_token: string }>("/api/auth/login", {
        method: "POST", body: JSON.stringify({ username, password }),
      });
      csrfToken = result.csrf_token;
      return result.user;
    },
    register: async (username: string, password: string) => {
      await refreshCsrf();
      const result = await request<{ user: { username: string }; csrf_token: string }>("/api/auth/register", {
        method: "POST", body: JSON.stringify({ username, password }),
      });
      csrfToken = result.csrf_token;
      return result.user;
    },
    logout: async () => {
      await request<{ status: string }>("/api/auth/logout", { method: "POST", body: "{}" });
      csrfToken = "";
    },
  },
  health: () => request<{ status: string }>("/health"),

  chat: (
    message: string,
    conversationId?: string,
    model?: string,
    workflow?: { name: GuidedWorkflow; args: Record<string, unknown> },
  ) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message,
        conversation_id: conversationId,
        model,
        workflow: workflow?.name,
        workflow_args: workflow?.args,
      }),
    }),

  streamChat: (
    message: string,
    conversationId?: string,
    model?: string,
    onEvent?: (event: StreamEvent) => void,
    onEnd?: () => void,
    workflow?: { name: GuidedWorkflow; args: Record<string, unknown> },
  ) => {
    const controller = new AbortController();
    fetch(`${API_BASE}/api/chat/stream`, {
      method: "POST",
      credentials: "include",
      body: JSON.stringify({
        message,
        conversation_id: conversationId,
        model,
        workflow: workflow?.name,
        workflow_args: workflow?.args,
      }),
      signal: controller.signal,
      headers: { "Content-Type": "application/json", Accept: "text/event-stream", "X-CSRF-Token": csrfToken },
    })
      .then(async (res) => {
        if (!res.ok || !res.body) {
          const body = await res.text().catch(() => "");
          throw new Error(body || `Stream failed: ${res.status}`);
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n\n");
          buffer = lines.pop() || "";
          for (const line of lines) {
            if (line.startsWith("data: ")) {
              try {
                const event = JSON.parse(line.slice(6)) as StreamEvent;
                onEvent?.(event);
              } catch {
                // ignore malformed SSE lines
              }
            }
          }
        }
        onEnd?.();
      })
      .catch((err) => {
        onEvent?.({
          type: "error",
          content: err instanceof Error ? err.message : "Stream failed",
          done: true,
        });
        onEnd?.();
      });

    return controller;
  },

  approve: (body: ApproveRequest) =>
    request<ChatResponse>(
      "/api/approve",
      { method: "POST", body: JSON.stringify(body) }
    ),

  listConversations: (search?: string) =>
    request<Conversation[]>(
      `/api/conversations${search ? `?search=${encodeURIComponent(search)}` : ""}`
    ),

  getMessages: (conversationId: string) =>
    request<ChatMessage[]>(`/api/conversations/${conversationId}/messages`),

  getConversation: (conversationId: string) =>
    request<{
      id: string;
      title: string;
      created_at?: string;
      updated_at?: string;
    }>(`/api/conversations/${conversationId}`),

  deleteConversation: (conversationId: string) =>
    request<{ status: string; conversation_id: string }>(
      `/api/conversations/${conversationId}`,
      { method: "DELETE" }
    ),

  deleteAccount: (password: string) =>
    request<{ status: string; user_id: string }>("/api/account", {
      method: "DELETE",
      body: JSON.stringify({ password }),
    }),

  tokenUsage: () => request<TokenUsage>("/api/token-usage"),

  dashboardStats: () => request<DashboardStats>("/api/dashboard/stats"),

  updateConversation: (conversationId: string, title: string) =>
    request<{
      id: string;
      title: string;
      updated_at?: string;
    }>(`/api/conversations/${conversationId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  listModels: () =>
    request<{ models: Array<{ id: string; name: string; default: boolean }>; default: string }>(
      "/api/models"
    ),

  getSettings: () => request<UserSettings>("/api/settings"),

  updateSettings: (settings: Partial<UserSettings>) =>
    request<UserSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
};

// ---------------------------------------------------------------------------
// Client-side export helpers (no backend required)
// ---------------------------------------------------------------------------

const safeFilename = (title: string, ext: string): string => {
  const safe = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60) || "conversation";
  return `${safe}-${Date.now()}.${ext}`;
}

function downloadBlob(content: string, filename: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportConversationAsMarkdown(
  conversationId: string,
  title: string,
  messages: ChatMessage[]
) {
  const lines: string[] = [];
  lines.push(`# ${title}`);
  lines.push(`Conversation ID: ${conversationId}`);
  lines.push(`Exported: ${new Date().toISOString()}`);
  lines.push("");

  for (const m of messages) {
    const roleLabel = m.role === "user" ? "## User" : m.role === "assistant" ? "## Assistant" : `## ${m.role.charAt(0).toUpperCase() + m.role.slice(1)}`;
    const ts = m.created_at ? ` _( ${new Date(m.created_at).toLocaleString()} )_` : "";
    lines.push(`${roleLabel}${ts}`);
    lines.push("");
    lines.push(m.content);
    lines.push("");
    lines.push("---");
    lines.push("");
  }

  downloadBlob(lines.join("\n"), safeFilename(title, "md"), "text/markdown");
}

export function exportConversationAsJson(
  conversationId: string,
  title: string,
  messages: ChatMessage[]
) {
  const payload = {
    conversation_id: conversationId,
    title,
    exported_at: new Date().toISOString(),
    messages,
  };
  downloadBlob(
    JSON.stringify(payload, null, 2),
    safeFilename(title, "json"),
    "application/json"
  );
}
