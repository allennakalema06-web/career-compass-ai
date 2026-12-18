import { useState, useEffect, useCallback } from "react";
import { Navbar } from "@/components/Navbar";
import { useNavigate } from "react-router-dom";
import { api, exportConversationAsMarkdown, exportConversationAsJson } from "@/lib/api";
import { type Conversation } from "@/types";
import { Clock, Search, X, Download } from "lucide-react";

const CHAT_ROUTE = "/chat";

export default function History() {
  const navigate = useNavigate();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const loadConversations = useCallback(async (searchTerm?: string) => {
    setLoading(true);
    setError(null);
    try {
      const results = await api.listConversations(searchTerm);
      setConversations(results);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const openConversation = useCallback((conversationId: string) => {
    navigate(`${CHAT_ROUTE}?conversationId=${encodeURIComponent(conversationId)}`);
  }, [navigate]);

  const handleSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setSearch(e.target.value);
    loadConversations(e.target.value);
  };

  const handleClearSearch = () => {
    setSearch("");
    loadConversations();
  };

  const handleDeleteConversation = async (cid: string) => {
    if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
    try {
      await api.deleteConversation(cid);
      loadConversations(search || undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete conversation");
    }
  };

  const handleExportConversation = async (cid: string, title: string) => {
    try {
      const msgs = await api.getMessages(cid);
      const messages: Array<{
        id: string;
        role: string;
        content: string;
        created_at?: string;
      }> = msgs.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        created_at: m.created_at,
      }));
      exportConversationAsMarkdown(cid, title, messages as any);
      exportConversationAsJson(cid, title, messages as any);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export conversation");
    }
  };

  return (
    <div className="min-h-screen">
      <Navbar />
      <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="flex items-center gap-2 mb-8">
          <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary">
            <Clock size={20} />
          </div>
          <h1 className="text-2xl font-bold text-cc-text">Conversation history</h1>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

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

        {loading ? (
          <p className="text-cc-text-secondary">Loading…</p>
        ) : conversations.length === 0 ? (
          <div className="text-center text-cc-text-secondary py-10">
            {search
              ? "No conversations match your search."
              : "No conversations yet. Start one in the agent chat."}
          </div>
        ) : (
          <div className="card">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-cc-border">
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">Title</th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">Updated</th>
                  <th className="px-5 py-3 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {conversations.map((c) => (
                  <tr
                    key={c.id}
                    className="border-b border-cc-border hover:bg-cc-surface-hover transition-colors cursor-pointer"
                    onClick={() => openConversation(c.id)}
                  >
                    <td className="px-5 py-3 text-cc-text">{c.title}</td>
                    <td className="px-5 py-3 text-cc-text-secondary text-sm">
                      {new Date(c.updated_at).toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-cc-text-secondary text-sm">
                      <span
                        className={`text-xs ${
                          c.conversation_type === "roadmap"
                            ? "text-cc-primary font-medium"
                            : "text-cc-text-secondary"
                        }`}
                      >
                        {c.conversation_type === "roadmap" ? "Roadmap" : "Conversation"}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="flex items-center gap-1 justify-end">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleExportConversation(c.id, c.title);
                          }}
                          className="text-xs text-cc-primary hover:underline"
                          aria-label={`Export ${c.title}`}
                        >
                          <Download size={18} /> Export
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteConversation(c.id);
                          }}
                          className="text-xs text-cc-danger hover:underline ml-2"
                          aria-label={`Delete ${c.title}`}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
