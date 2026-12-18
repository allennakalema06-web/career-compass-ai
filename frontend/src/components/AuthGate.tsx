import { useState, type FormEvent } from "react";
import { Compass } from "lucide-react";
import { useAuth } from "@/context/AuthContext";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { user, loading, login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(""); setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      if (mode === "login") await login(String(form.get("username")), String(form.get("password")));
      else await register(String(form.get("username")), String(form.get("password")));
    } catch {
      setError(mode === "login" ? "Unable to sign in with those details." : "Unable to create the account. Choose another username and check the password requirements.");
    } finally { setBusy(false); }
  }
  if (loading) return <main className="min-h-screen grid place-items-center text-cc-text-secondary" role="status">Loading your secure session…</main>;
  if (user) return <>{children}</>;
  return (
    <main className="min-h-screen aurora-hero grid place-items-center px-4 py-12">
      <section className="card w-full max-w-md">
        <div className="mb-6 flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-cc-primary text-cc-on-primary"><Compass /></span><div><h1 className="text-xl">CareerCompass AI</h1><p className="text-sm text-cc-text-secondary">Sign in to continue</p></div></div>
        <div className="mb-5 grid grid-cols-2 gap-2" role="tablist" aria-label="Account access">
          <button type="button" role="tab" aria-selected={mode === "login"} className={mode === "login" ? "btn btn-primary" : "btn btn-secondary"} onClick={() => { setMode("login"); setError(""); }}>Sign in</button>
          <button type="button" role="tab" aria-selected={mode === "register"} className={mode === "register" ? "btn btn-primary" : "btn btn-secondary"} onClick={() => { setMode("register"); setError(""); }}>Create account</button>
        </div>
        <form onSubmit={submit} className="space-y-4">
          <label className="block text-sm font-medium">Username<input className="input mt-1" name="username" autoComplete="username" minLength={3} maxLength={64} pattern="[A-Za-z0-9_.-]+" required /></label>
          <label className="block text-sm font-medium">Password<input className="input mt-1" name="password" type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={12} maxLength={128} required />{mode === "register" && <span className="mt-1 block text-xs text-cc-text-secondary">Use at least 12 characters.</span>}</label>
          {error && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p>}
          <button className="btn btn-primary w-full" type="submit" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
        </form>
      </section>
    </main>
  );
}
