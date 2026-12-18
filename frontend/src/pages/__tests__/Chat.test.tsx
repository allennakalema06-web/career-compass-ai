import { render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Chat, { generateConversationTitle } from "@/pages/Chat";
import { api } from "@/lib/api";

vi.mock("@/components/Navbar", () => ({ Navbar: () => null }));
vi.mock("@/components/VoiceRecorder", () => ({ VoiceRecorder: () => null }));
vi.mock("@/components/TTSBar", () => ({ TTSBar: () => null }));
vi.mock("@/components/CopyToast", () => ({ CopyToast: () => null }));
vi.mock("@/components/ThemeToggle", () => ({ ThemeToggle: () => null }));
vi.mock("@/components/MarkdownRenderer", () => ({
  MarkdownRenderer: ({ children }: { children: React.ReactNode }) => (
    <span className="mock-markdown">{children}</span>
  ),
}));
vi.mock("@/lib/api", () => ({
  api: {
    health: vi.fn(),
    getConversation: vi.fn(),
    getMessages: vi.fn(),
    updateConversation: vi.fn(),
    deleteConversation: vi.fn(),
    chat: vi.fn(),
    streamChat: vi.fn(),
    approve: vi.fn(),
  },
}));

const mockGetConversation = vi.mocked(api.getConversation);
const mockGetMessages = vi.mocked(api.getMessages);
const mockUpdateConversation = vi.mocked(api.updateConversation);
const mockHealth = vi.mocked(api.health);

// jsdom in this vitest run does not expose localStorage by default; provide a
// minimal store so the chat's localStorage-backed restore path can be tested.
const localStorageStore = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (key: string) => localStorageStore.get(key) ?? null,
    setItem: (key: string, value: string) => localStorageStore.set(key, value),
    removeItem: (key: string) => localStorageStore.delete(key),
    clear: () => localStorageStore.clear(),
  },
});

const renderChat = (initialEntry: string) => {
  const testRouter = createMemoryRouter([{ path: "/chat", element: <Chat /> }], {
    initialEntries: [initialEntry],
  });
  return render(<RouterProvider router={testRouter} />);
};

describe("generateConversationTitle", () => {
  it("derives the title from the first user message", () => {
    expect(generateConversationTitle("How can I prepare for my first interview?")).toBe(
      "How can I prepare for my first interview?"
    );
  });

  it("truncates long messages at a word boundary", () => {
    const title = generateConversationTitle(
      "Create a personalised learning roadmap for becoming a data analyst in the technology sector."
    );
    expect(title.length).toBeLessThanOrEqual(60);
    expect(title.endsWith("…")).toBe(true);
    expect(title.slice(0, title.length - 1).endsWith("data")).toBe(true);
  });

  it("returns New Conversation for empty input", () => {
    expect(generateConversationTitle("")).toBe("New Conversation");
    expect(generateConversationTitle("   ")).toBe("New Conversation");
  });
});

describe("Chat navigation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    mockHealth.mockResolvedValue({ status: "ok" });
  });

  it("opens the conversation from the URL conversationId parameter", async () => {
    mockGetConversation.mockResolvedValue({
      id: "c1",
      title: "How can I prepare for my first interview?",
      conversation_type: "conversation",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    } as unknown as never);
    mockGetMessages.mockResolvedValue([
      { id: "m1", role: "user", content: "How can I prepare for my first interview?", created_at: "2026-01-01T00:00:00Z" },
      { id: "m2", role: "assistant", content: "Practise coding problems and behavioural answers.", created_at: "2026-01-01T00:01:00Z" },
    ]);

    renderChat("/chat?conversationId=c1");

    await waitFor(() => expect(mockGetConversation).toHaveBeenCalledWith("c1"));
    await waitFor(() => expect(mockGetMessages).toHaveBeenCalledWith("c1"));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "How can I prepare for my first interview?" })
      ).toBeInTheDocument()
    );
    await waitFor(() =>
      expect(screen.getByText("Practise coding problems and behavioural answers.")).toBeInTheDocument()
    );
    expect(localStorage.getItem("career-compass-active-conversation")).toBe("c1");
    expect(mockUpdateConversation).not.toHaveBeenCalled();
  });

  it("preserves the selected conversation when restored from localStorage", async () => {
    localStorage.setItem("career-compass-active-conversation", "c9");
    mockGetConversation.mockResolvedValue({
      id: "c9",
      title: "Saved conversation",
      conversation_type: "conversation",
    } as unknown as never);
    mockGetMessages.mockResolvedValue([]);

    renderChat("/chat");

    await waitFor(() =>
      expect(screen.getByText("Saved conversation")).toBeInTheDocument()
    );
    expect(mockGetConversation).toHaveBeenCalledWith("c9");
  });
});
