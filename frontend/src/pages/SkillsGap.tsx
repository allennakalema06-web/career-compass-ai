import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import type { ChatResponse } from "@/types";
import { WorkflowResult } from "@/components/WorkflowResult";
import { Target } from "lucide-react";

export default function SkillsGap() {
  const [targetRole, setTargetRole] = useState("");
  const [currentSkills, setCurrentSkills] = useState("");
  const [sector, setSector] = useState("Technology");
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const msg = `Analyze the skills gap for the role "${targetRole}" in the ${sector} sector. My current skills: ${currentSkills || "(none provided)"}`;
      const res = await api.chat(
        msg,
        undefined,
        localStorage.getItem("career-compass-model") || "gpt-4o-mini",
        { name: "skills_gap", args: { target_role: targetRole, target_sector: sector, current_skills: currentSkills || undefined } },
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Skills gap analysis failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen">
      <Navbar />
      <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="flex items-center gap-2 mb-8">
          <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary">
            <Target size={20} />
          </div>
          <h1 className="text-2xl font-bold text-cc-text">Skills gap analysis</h1>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="card space-y-4">
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Target role
            </label>
            <input
              className="input"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder="e.g. AI Engineer, Product Manager"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Sector
            </label>
            <select
              className="input"
              value={sector}
              onChange={(e) => setSector(e.target.value)}
            >
              <option>Technology</option>
              <option>Healthcare</option>
              <option>Business</option>
              <option>Finance</option>
              <option>Engineering</option>
              <option>Creative</option>
              <option>Law</option>
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Your current skills (comma-separated)
            </label>
            <input
              className="input"
              value={currentSkills}
              onChange={(e) => setCurrentSkills(e.target.value)}
              placeholder="Python, SQL, project management…"
            />
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading}
          >
            {loading ? "Analyzing…" : "Analyze skills gap"}
          </button>
        </form>

        {result && <WorkflowResult response={result} />}
      </div>
    </div>
  );
}
