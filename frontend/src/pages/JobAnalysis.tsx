import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import type { ChatResponse } from "@/types";
import { WorkflowResult } from "@/components/WorkflowResult";
import { FileText, Play } from "lucide-react";

const SAMPLE_JOB_DESCRIPTIONS: Array<{
  id: string;
  title: string;
  level: "Entry-level" | "Junior";
  description: string;
}> = [
  {
    id: "junior-dev",
    title: "Junior Frontend Developer",
    level: "Junior",
    description:
      "We are looking for a Junior Frontend Developer to join our growing product team. " +
      "You will work with React, TypeScript, and modern CSS to build responsive web interfaces. " +
      "Responsibilities include implementing UI designs, collaborating with designers and " +
      "backend engineers, writing tests, and participating in code reviews. " +
      "Requirements: 1+ years of experience with JavaScript/TypeScript, familiarity with React, " +
      "HTML/CSS, Git, and a basic understanding of REST APIs. " +
      "Nice to have: Next.js, Tailwind CSS, and accessibility best practices.",
  },
  {
    id: "data-analyst-entry",
    title: "Data Analyst (Entry-Level)",
    level: "Entry-level",
    description:
      "Join our analytics team as an Entry-Level Data Analyst. You will help turn raw data " +
      "into actionable insights using SQL, Excel, and visualization tools. " +
      "Responsibilities include querying databases, building dashboards, cleaning datasets, " +
      "and supporting business stakeholders with reports. " +
      "Requirements: strong SQL skills, comfort with spreadsheets, attention to detail, " +
      "and the ability to communicate findings clearly. " +
      "Nice to have: Python (pandas), Tableau or Power BI, and basic statistics.",
  },
  {
    id: "ux-designer-junior",
    title: "Junior UX Designer",
    level: "Junior",
    description:
      "We are seeking a Junior UX Designer to help shape intuitive, accessible product experiences. " +
      "You will conduct user research, create wireframes and prototypes, run usability tests, " +
      "and collaborate with product managers and engineers. " +
      "Requirements: familiarity with Figma or similar design tools, understanding of " +
      "user-centred design principles, and a portfolio showing design process. " +
      "Nice to have: usability testing experience, accessibility (WCAG) knowledge, " +
      "and basic prototyping with code.",
  },
];

export default function JobAnalysis() {
  const [jobDescription, setJobDescription] = useState("");
  const [background, setBackground] = useState("");
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sampleId, setSampleId] = useState<string | null>(null);

  const loadSample = (id: string) => {
    const sample = SAMPLE_JOB_DESCRIPTIONS.find((s) => s.id === id);
    if (sample) {
      setJobDescription(sample.description);
      setSampleId(id);
    }
  };

  const clearSample = () => {
    setJobDescription("");
    setSampleId(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const msg = `Analyze this job description:\n\n${jobDescription}\n\nUser background: ${background || "(none provided)"}`;
      const res = await api.chat(
        msg,
        undefined,
        localStorage.getItem("career-compass-model") || "gpt-4o-mini",
        { name: "job_analysis", args: { job_description: jobDescription, user_background: background || undefined } },
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Job analysis failed");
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
            <FileText size={20} />
          </div>
          <h1 className="text-2xl font-bold text-cc-text">Job description analysis</h1>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        {sampleId && (
          <div className="mb-4 rounded-xl border-cc-primary/20 bg-cc-primary/5 p-3 text-cc-primary text-xs flex items-center gap-2">
            <Play size={16} />
            <span>
              Using a demonstration sample ("{SAMPLE_JOB_DESCRIPTIONS.find((s) => s.id === sampleId)?.title}").{" "}
              These are example descriptions for testing, not real job vacancies.
            </span>
            <button
              onClick={clearSample}
              className="ml-2 text-xs underline underline-offset-4 hover:text-cc-primary"
            >
              Clear sample
            </button>
          </div>
        )}

        <div className="mb-6 card p-4">
          <p className="text-sm text-cc-text-secondary mb-3">
            Try a sample job description (demonstration examples only):
          </p>
          <div className="flex flex-wrap gap-2">
            {SAMPLE_JOB_DESCRIPTIONS.map((sample) => (
              <button
                key={sample.id}
                onClick={() => loadSample(sample.id)}
                disabled={sampleId === sample.id}
                className={`text-xs rounded-lg border px-3 py-2 text-sm transition-colors ${
                  sampleId === sample.id
                    ? "bg-cc-primary border-cc-primary text-cc-on-primary"
                    : "bg-cc-surface border-cc-border text-cc-text hover:bg-cc-surface-hover"
                }`}
              >
                {sample.level} — {sample.title}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSubmit} className="card space-y-4">
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Job description
            </label>
            <textarea
              className="input h-48"
              value={jobDescription}
              onChange={(e) => setJobDescription(e.target.value)}
              placeholder="Paste the full job description here…"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Your background (optional)
            </label>
            <textarea
              className="input h-24"
              value={background}
              onChange={(e) => setBackground(e.target.value)}
              placeholder="Your resume summary, skills, or experience…"
            />
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading}
          >
            {loading ? "Analyzing…" : "Analyze job description"}
          </button>
        </form>

        {result && <WorkflowResult response={result} />}
      </div>
    </div>
  );
}
