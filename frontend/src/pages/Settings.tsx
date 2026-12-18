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
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteSuccess, setDeleteSuccess] = useState(false);

  const parseErrorMessage = (err: unknown, fallback: string): string => {
    if (!(err instanceof Error) || !err.message) return fallback;
    try {
      const parsed = JSON.parse(err.message) as {
        detail?: string | Array<{ msg?: string }>;
      };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) {
        return parsed.detail;
      }
      if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
        const messages = parsed.detail
          .map((item) => item?.msg)
          .filter((msg): msg is string => Boolean(msg && msg.trim()));
        if (messages.length > 0) return messages.join(" ");
      }
    } catch {
      // Plain-text error message
    }
    return err.message;
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleting(true);
    setDeleteError(null);
    try {
      await api.deleteAccount(deletePassword);
      setDeleteSuccess(true);
      setTimeout(() => {
        window.location.href = "/";
      }, 1200);
    } catch (err: unknown) {
      setDeleteError(parseErrorMessage(err, "Account deletion failed."));
    } finally {
      setDeleting(false);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([api.listModels(), api.getSettings()])
      .then(([modelsData, userSettings]) => {
        if (!active) return;
        setModels(modelsData.models);
        setDefaultModel(modelsData.default);
        const validSavedModel = modelsData.models.some(
          (m) => m.id === userSettings.default_model
        )
          ? userSettings.default_model
          : modelsData.default;
        setSelectedModel(validSavedModel);
        setTemperature(String(userSettings.temperature));
        setMaxTokens(String(userSettings.max_tokens));
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(parseErrorMessage(err, "Failed to load settings."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleModelChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setSelectedModel(e.target.value);
    setSaved(false);
    setSaveError(null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(false);
    setSaveError(null);

    const parsedTemperature = Number(temperature);
    const parsedMaxTokens = Number(maxTokens);
    if (temperature.trim() === "" || !Number.isFinite(parsedTemperature)) {
      setSaveError("Temperature must be a valid number between 0.0 and 2.0.");
      return;
    }
    if (maxTokens.trim() === "" || !Number.isInteger(parsedMaxTokens)) {
      setSaveError("Max tokens must be a valid whole number between 1 and 8192.");
      return;
    }

    setSaving(true);
    try {
      const updated = await api.updateSettings({
        default_model: selectedModel,
        temperature: parsedTemperature,
        max_tokens: parsedMaxTokens,
      });
      setSelectedModel(updated.default_model);
      setTemperature(String(updated.temperature));
      setMaxTokens(String(updated.max_tokens));
      setSaved(true);
    } catch (err: unknown) {
      setSaveError(parseErrorMessage(err, "Failed to save settings."));
    } finally {
      setSaving(false);
    }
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
          <div
            role="alert"
            className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm"
          >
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
            These settings control the model, temperature, and maximum token limit used
            for your AI requests. Changes are validated and saved to your account.
          </p>
          <form onSubmit={handleSave} noValidate className="space-y-4">
            {saveError && (
              <div
                role="alert"
                className="rounded-xl border-cc-danger/20 bg-cc-danger/10 p-3 text-cc-danger text-sm"
              >
                {saveError}
              </div>
            )}
            <div>
              <label
                htmlFor="settings-default-model"
                className="block text-sm font-medium text-cc-text-secondary mb-1"
              >
                Default model
              </label>
              {loading ? (
                <span className="text-cc-text-secondary text-sm">Loading settings…</span>
              ) : (
                <select
                  id="settings-default-model"
                  className="input"
                  value={selectedModel}
                  onChange={handleModelChange}
                  disabled={loading || saving || models.length === 0}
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
                Selected: <span className="font-mono">{selectedModel || defaultModel}</span>
              </p>
            </div>
            <div>
              <label
                htmlFor="settings-temperature"
                className="block text-sm font-medium text-cc-text-secondary mb-1"
              >
                Temperature
              </label>
              <input
                id="settings-temperature"
                className="input"
                type="number"
                step="0.1"
                min="0"
                max="2"
                value={temperature}
                disabled={loading || saving}
                onChange={(e) => {
                  setTemperature(e.target.value);
                  setSaved(false);
                  setSaveError(null);
                }}
              />
            </div>
            <div>
              <label
                htmlFor="settings-max-tokens"
                className="block text-sm font-medium text-cc-text-secondary mb-1"
              >
                Max tokens
              </label>
              <input
                id="settings-max-tokens"
                className="input"
                type="number"
                min="1"
                max="8192"
                value={maxTokens}
                disabled={loading || saving}
                onChange={(e) => {
                  setMaxTokens(e.target.value);
                  setSaved(false);
                  setSaveError(null);
                }}
              />
            </div>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={loading || saving || !selectedModel}
            >
              {saving ? "Saving…" : "Save settings"}
            </button>
            {saved && (
              <span className="text-xs text-cc-primary mt-2 ml-3 inline-block" role="status">
                Saved.
              </span>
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
            <li>Conversation history and AI settings are stored locally in SQLite.</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
