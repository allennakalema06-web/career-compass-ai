import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Dashboard from "@/pages/Dashboard";
import { api } from "@/lib/api";
import type { Conversation, DashboardStats } from "@/types";

vi.mock("@/components/Navbar", () => ({
  Navbar: () => null,
}));
vi.mock("react-router-dom", () => ({
  ...vi.importActual("react-router-dom"),
  Link: ({ children, to, ...props }: any) => (
    <a href={to} data-link-to={to} {...props}>
      {children}
    </a>
  ),
  useNavigate: vi.fn(() => vi.fn()),
  useLocation: vi.fn(() => ({ pathname: "/" })),
}));
vi.mock("@/lib/api", () => ({
  api: {
    dashboardStats: vi.fn(),
    listConversations: vi.fn(),
  },
}));

const mockDashboardStats = vi.mocked(api.dashboardStats);
const mockListConversations = vi.mocked(api.listConversations);

const emptyStats: DashboardStats = {
  conversations: 0,
  job_analyses: 0,
  roadmaps: 0,
};

describe("Dashboard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("displays zero stats for an empty account", async () => {
    mockDashboardStats.mockResolvedValue(emptyStats);
    mockListConversations.mockResolvedValue([]);
    render(<Dashboard />);
    await waitFor(() =>
      expect(screen.getAllByText("0").length).toBeGreaterThanOrEqual(3)
    );
    expect(screen.getByText("No conversations yet")).toBeInTheDocument();
  });

  it("displays real per-user conversation count", async () => {
    const conversations: Conversation[] = [
      { id: "c1", title: "First chat", updated_at: "2026-01-01T00:00:00Z" },
      { id: "c2", title: "Second chat", updated_at: "2026-01-02T00:00:00Z" },
      { id: "c3", title: "Third chat", updated_at: "2026-01-03T00:00:00Z" },
    ];
    mockDashboardStats.mockResolvedValue({
      ...emptyStats,
      conversations: 3,
    });
    mockListConversations.mockResolvedValue(conversations);
    render(<Dashboard />);
    await waitFor(() =>
      expect(screen.getByText("3")).toBeInTheDocument()
    );
    expect(screen.getByText("First chat")).toBeInTheDocument();
    expect(screen.getByText("Second chat")).toBeInTheDocument();
    expect(screen.getByText("Third chat")).toBeInTheDocument();
  });

  it("shows error state when stats fetch fails", async () => {
    mockDashboardStats.mockRejectedValue(new Error("Server error"));
    mockListConversations.mockResolvedValue([]);
    render(<Dashboard />);
    await waitFor(() =>
      expect(screen.getByText(/Server error/)).toBeInTheDocument()
    );
  });

  it("lists roadmaps in their own section and out of recent conversations", async () => {
    mockDashboardStats.mockResolvedValue({
      ...emptyStats,
      conversations: 2,
      roadmaps: 1,
    });
    mockListConversations.mockResolvedValue([
      { id: "c1", title: "First chat", updated_at: "2026-01-01T00:00:00Z" },
      {
        id: "r1",
        title: "Data analyst roadmap",
        updated_at: "2026-01-02T00:00:00Z",
        conversation_type: "roadmap",
      },
    ]);
    render(<Dashboard />);
    await waitFor(() => expect(screen.getByText("2")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText("1")).toBeInTheDocument());
    expect(screen.getByText("First chat")).toBeInTheDocument();
    expect(screen.getByText("Data analyst roadmap")).toBeInTheDocument();

    // The roadmap appears in the roadmaps section ...
    const roadmapHeading = screen.getByRole("heading", { name: "Roadmaps" });
    const roadmapSection = roadmapHeading.closest(".card");
    expect(roadmapSection).toBeInTheDocument();
    expect(roadmapSection!.querySelector("table")?.textContent).toContain(
      "Data analyst roadmap"
    );
    // ... and is not rendered as an ordinary conversation row.
    const conversationsHeading = screen.getByRole("heading", {
      name: "Recent conversations",
    });
    const conversationsSection = conversationsHeading.closest(".card");
    expect(
      conversationsSection!.querySelector("table")?.textContent
    ).not.toContain("Data analyst roadmap");
  });
});
