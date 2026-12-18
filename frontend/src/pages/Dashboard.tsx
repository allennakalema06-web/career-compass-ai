import { useState, useEffect, useCallback } from "react";
import { Navbar } from "@/components/Navbar";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { type Conversation, type DashboardStats } from "@/types";
import { Search, X, Compass, Activity, BarChart3 } from "lucide-react";

const CHAT_ROUTE = "/chat";

export default function Dashboard() {
  const navigate = useNavigate();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const loadConversations = useCallback(async (searchTerm?: string) => {
    setError(null);
    try {
      const results = await api.listConversations(searchTerm);
      setConversations(results);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history");
    }
  }, []);

  const loadStats = useCallback(async () => {
    setStatsLoading(true);
    setError(null);
    try {
      const data = await api.dashboardStats();
      setStats(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load statistics");
      setStats({ conversations: 0, job_analyses: 0, roadmaps: 0 });
    } finally {
      setStatsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadConversations();
    loadStats();
  }, [loadConversations, loadStats]);

  const handleSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setSearch(e.target.value);
    loadConversations(e.target.value);
  };

  const handleClearSearch = () => {
    setSearch("");
    loadConversations();
  };

  const openConversation = useCallback((conversationId: string) => {
    navigate(`${CHAT_ROUTE}?conversationId=${encodeURIComponent(conversationId)}`);
  }, [navigate]);

  const ordinaryConversations = conversations.filter(
    (c: Conversation) => c.conversation_type !== "roadmap"
  );
  const roadmaps = conversations.filter(
    (c: Conversation) => c.conversation_type === "roadmap"
  );

  const rows = ordinaryConversations.map((c: Conversation) => (
    <tr
      key={c.id}
      className="hover:bg-cc-surface-hover transition-colors cursor-pointer"
      onClick={() => openConversation(c.id)}
    >
      <td className="px-5 py-3 text-cc-text">{c.title}</td>
      <td className="px-5 py-3 text-cc-text-secondary text-sm">
        {c.conversation_type === "roadmap" ? "Roadmap" : "Conversation"}
      </td>
      <td className="px-5 py-3">
        <span className="status-badge status-approved">
          \u25CF Approved
        </span>
      </td>
      <td className="px-5 py-3 text-cc-text-secondary text-sm text-right">
        {new Date(c.updated_at).toLocaleString()}
      </td>
    </tr>
  ));

  return (
    <div className="min-h-screen">
      <Navbar />
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-2xl font-bold text-cc-text">Dashboard</h1>
            <p className="text-sm text-cc-text-secondary">
              Overview of your conversations and recent activity.
            </p>
          </div>
          <Link
            to={CHAT_ROUTE}
            onClick={() => {
              localStorage.removeItem("career-compass-active-conversation");
            }}
            className="btn btn-primary"
          >
            New conversation
          </Link>
        </div>

        {error && (
          <div className="mb-6 rounded-xl border-cc-danger bg-cc-danger/10 border-cc-danger/20 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
          <div
            key="conversations"
            className="card p-5"
          >
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
                  Conversations
                </div>
                <div className="text-2xl font-bold text-cc-text">
                  {statsLoading ? "--" : stats?.conversations ?? 0}
                </div>
              </div>
              <div className="w-12 h-12 rounded-xl bg-cc-primary-light flex items-center justify-center text-cc-primary">
                <Activity size={20} />
              </div>
            </div>
          </div>
          <div
            key="job-analyses"
            className="card p-5"
          >
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
                  Job analyses
                </div>
                <div className="text-2xl font-bold text-cc-text">
                  {statsLoading ? "--" : stats?.job_analyses ?? 0}
                </div>
              </div>
              <div className="w-12 h-12 rounded-xl bg-cc-primary-light flex items-center justify-center text-cc-primary">
                <BarChart3 size={20} />
              </div>
            </div>
          </div>
          <div
            key="roadmaps"
            className="card p-5"
          >
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
                  Roadmaps
                </div>
                <div className="text-2xl font-bold text-cc-text">
                  {statsLoading ? "--" : stats?.roadmaps ?? 0}
                </div>
              </div>
              <div className="w-12 h-12 rounded-xl bg-cc-primary-light flex items-center justify-center text-cc-primary">
                <Compass size={20} />
              </div>
            </div>
          </div>
        </div>

        <div className="relative mb-6">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-cc-text-secondary" />
          <input
            type="search"
            className="input pl-10"
            value={search}
            onChange={handleSearchChange}
            placeholder="Search conversations…"
          />
          {search && (
            <button
              onClick={handleClearSearch}
              className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-cc-text-secondary hover:text-cc-text"
              title="Clear search"
              aria-label="Clear search"
            >
              <X size={18} />
            </button>
          )}
        </div>

        <div className="card">
          <div className="flex items-center justify-between px-5 py-4 border-b border-cc-border">
            <h3 className="font-semibold text-cc-text">Recent conversations</h3>
            <Link to="/history" className="text-xs text-cc-primary hover:text-cc-primary-hover">
              View all
            </Link>
          </div>
          <div className="table-wrap max-h-[300px] overflow-y-auto border border-cc-border rounded-xl">
            <table>
              <thead className="sticky top-0 bg-cc-surface z-10">
                <tr className="text-left">
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border">
                    Title
                  </th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border">
                    Type
                  </th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border">
                    Status
                  </th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border text-right">
                    Updated
                  </th>
                </tr>
              </thead>
              <tbody>
                {ordinaryConversations.slice(0, 5).length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-5 py-8 text-center">
                      <div className="flex flex-col items-center gap-2">
                        <p className="text-cc-text-secondary">
                          No conversations yet
                        </p>
                        <Link
                          to={CHAT_ROUTE}
                          onClick={() => {
                            localStorage.removeItem("career-compass-active-conversation");
                          }}
                          className="btn btn-primary text-sm"
                        >
                          Start a conversation
                        </Link>
                      </div>
                    </td>
                  </tr>
                ) : (
                  rows.slice(0, 5)
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {roadmaps.length > 0 ? (
        <div className="card mt-8">
          <div className="flex items-center justify-between px-5 py-4 border-b border-cc-border">
            <h3 className="font-semibold text-cc-text">Roadmaps</h3>
            <Link to="/roadmap" className="text-xs text-cc-primary hover:text-cc-primary-hover">
              Create roadmap
            </Link>
          </div>
          <div className="table-wrap max-h-[300px] overflow-y-auto border border-cc-border rounded-xl">
            <table>
              <thead className="sticky top-0 bg-cc-surface z-10">
                <tr className="text-left">
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border">
                    Title
                  </th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider border-b border-cc-border text-right">
                    Updated
                  </th>
                </tr>
              </thead>
              <tbody>
                {roadmaps.slice(0, 5).map((c) => (
                  <tr
                    key={c.id}
                    className="hover:bg-cc-surface-hover transition-colors cursor-pointer"
                    onClick={() => openConversation(c.id)}
                  >
                    <td className="px-5 py-3 text-cc-text">{c.title}</td>
                    <td className="px-5 py-3 text-cc-text-secondary text-sm text-right">
                      {new Date(c.updated_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="mt-8 flex items-center gap-2 text-cc-text-secondary">
          <Compass size={18} />
          <p>
            No roadmaps yet{" "}
            <Link
              to="/roadmap"
              className="text-cc-primary hover:text-cc-primary-hover font-medium"
            >
              create your first roadmap
            </Link>
            .
          </p>
        </div>
      )}
    </div>
  );
}
