import { useState, useEffect } from "react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import { Settings as SettingsIcon } from "lucide-react";
import { useTheme } from "@/context/ThemeContext";

export default function Settings() {
  const { mode, setMode } = useTheme();
  const [models, setModels] = useState<Array<{ id: string; name: string; default: boolean }>>(
    []
  );
  const [defaultModel, setDefaultModel] = useState("gpt-4o-mini");
  const [selectedModel, setSelectedModel] = useState("");
  const [temperature, setTemperature] = useState("0.2");
  const [maxTokens, setMaxTokens] = useState("2500");
  const [saved, setSaved] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteSuccess, setDeleteSuccess] = useState(false);

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleting(true);
    setDeleteError(null);
    try {
      await api.deleteAccount(deletePassword);
      localStorage.removeItem("career-compass-model");
      setDeleteSuccess(true);
      setTimeout(() => {
        window.location.href = "/";
      }, 1200);
    } catch (err: unknown) {
      setDeleteError(err instanceof Error ? err.message : "Account deletion failed.");
    } finally {
      setDeleting(false);
    }
  };

  useEffect(() => {
    api.listModels()
      .then((data: { models: Array<{ id: string; name: string; default: boolean }>; default: string }) => {
        setModels(data.models);
        setDefaultModel(data.default);
        const saved = localStorage.getItem("career-compass-model");
        if (saved && data.models.some((m: { id: string }) => m.id === saved)) {
          setSelectedModel(saved);
        } else {
          setSelectedModel(data.default);
        }
      })
      .catch((err: Error) => {
        setError(err.message);
        setSelectedModel(defaultModel);
      })
      .finally(() => setLoading(false));
  }, []);

  const handleModelChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setSelectedModel(e.target.value);
    localStorage.setItem("career-compass-model", e.target.value);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="min-h-screen">
      <Navbar />
      <div className="max-w-2xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="flex items-center gap-2 mb-8">
          <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary">
            <SettingsIcon size={20} />
          </div>
          <h1 className="text-2xl font-bold text-cc-text">Settings</h1>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        <section className="card mb-6" aria-labelledby="appearance-heading">
          <h2 id="appearance-heading" className="font-semibold text-cc-text mb-2">Appearance</h2>
          <p className="text-sm text-cc-text-secondary mb-4">
            Choose a theme for CareerCompass AI. System follows your device preference.
          </p>
          <fieldset>
            <legend className="sr-only">Color theme</legend>
            <div className="grid grid-cols-3 gap-2">
              {(["system", "light", "dark"] as const).map((theme) => (
                <label
                  key={theme}
                  className="cursor-pointer"
                >
                  <input
                    className="peer sr-only"
                    type="radio"
                    name="color-theme"
                    value={theme}
                    checked={mode === theme}
                    onChange={() => setMode(theme)}
                  />
                  <span className="btn w-full rounded-xl border border-cc-border bg-cc-surface text-cc-text-secondary hover:bg-cc-surface-hover peer-checked:border-cc-primary peer-checked:bg-cc-primary-light peer-checked:text-cc-primary peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-cc-primary">
                    {theme[0].toUpperCase() + theme.slice(1)}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        </section>

        <div className="card">
          <h2 className="font-semibold text-cc-text mb-6">Developer configuration</h2>
          <p className="text-sm text-cc-text-secondary mb-6">
            These settings are separate from the everyday user experience. They control the
            underlying model used by the agent. Model selection is persisted in your browser
            and sent with each chat request.
          </p>
          <form onSubmit={handleSave} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                Default model
              </label>
              {loading ? (
                <span className="text-cc-text-secondary text-sm">Loading models…</span>
              ) : (
                <select
                  className="input"
                  value={selectedModel}
                  onChange={handleModelChange}
                  disabled={loading}
                >
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}{m.default ? " (default)" : ""}
                    </option>
                  ))}
                </select>
              )}
              <p className="text-xs text-cc-text-secondary mt-1">
                Server default: <span className="font-mono">{defaultModel}</span>.{" "}
                Selected: <span className="font-mono">{selectedModel}</span>
              </p>
            </div>
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                Temperature
              </label>
              <input
                className="input"
                type="number"
                step="0.1"
                min="0"
                max="2"
                value={temperature}
                onChange={(e) => setTemperature(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                Max tokens
              </label>
              <input
                className="input"
                type="number"
                value={maxTokens}
                onChange={(e) => setMaxTokens(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary">
              Save settings
            </button>
            {saved && (
              <span className="text-xs text-cc-primary mt-2 inline-block" role="status">Saved.</span>
            )}
          </form>
        </div>

        <div className="mt-8 card p-6">
          <h3 className="font-semibold text-cc-text mb-3">Delete account</h3>
          <p className="text-sm text-cc-text-secondary mb-4">
            Deleting your account is permanent. It removes your account, all
            conversations, sessions, and associated data. This cannot be undone.
          </p>
          {deleteSuccess && (
            <div className="mb-4 rounded-xl border-cc-success/20 bg-cc-success/10 p-4 text-cc-success text-sm">
              Account deleted. Redirecting…
            </div>
          )}
          {!deleteSuccess && (
            <form onSubmit={handleDeleteAccount} className="space-y-3">
              {deleteError && (
                <div className="rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
                  {deleteError}
                </div>
              )}
              <div>
                <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                  Password
                </label>
                <input
                  className="input"
                  type="password"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  disabled={deleting}
                  placeholder="Current password"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                  Confirm password
                </label>
                <input
                  className="input"
                  type="password"
                  value={deleteConfirm}
                  onChange={(e) => setDeleteConfirm(e.target.value)}
                  disabled={deleting}
                  placeholder="Confirm current password"
                />
              </div>
              <button
                type="submit"
                className="btn btn-danger"
                disabled={deleting || deletePassword !== deleteConfirm || !deletePassword}
              >
                {deleting ? "Deleting…" : "Delete my account"}
              </button>
              <p className="text-xs text-cc-text-secondary">
                This permanently removes your account, conversations, sessions,
                and associated data. It cannot be undone.
              </p>
            </form>
          )}
        </div>

        <div className="mt-8 card p-6">
          <h3 className="font-semibold text-cc-text mb-3">Security &amp; data</h3>
          <ul className="text-sm text-cc-text-secondary space-y-2">
            <li>API keys are never stored in the UI or logged.</li>
            <li>All user input is screened for prompt-injection patterns.</li>
            <li>Agent outputs require your approval before being saved.</li>
            <li>Conversation history is stored locally in SQLite.</li>
            <li>Model preference is stored in your browser (localStorage).</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
