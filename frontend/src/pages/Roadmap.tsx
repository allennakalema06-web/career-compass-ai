import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { api } from "@/lib/api";
import type { ChatResponse } from "@/types";
import { WorkflowResult } from "@/components/WorkflowResult";
import { MapPin } from "lucide-react";

const EXPERIENCE_LEVELS = [
  { id: "beginner", label: "Complete beginner" },
  { id: "foundational", label: "Some foundational knowledge" },
  { id: "intermediate", label: "Intermediate" },
  { id: "working", label: "Already working in the field" },
];

const LEARNING_PREFERENCES = [
  { id: "structured_courses", label: "Structured online courses" },
  { id: "video_tutorials", label: "Video tutorials" },
  { id: "reading_docs", label: "Reading documentation and articles" },
  { id: "practical_projects", label: "Practical projects" },
  { id: "guided_exercises", label: "Guided exercises and coding challenges" },
  { id: "books", label: "Books and study notes" },
  { id: "mentorship", label: "Mentorship or peer learning" },
  { id: "combination", label: "A combination of different approaches" },
];

const RESOURCE_PREFERENCES = [
  { id: "free_only", label: "Free resources only" },
  { id: "free_and_paid", label: "Free and paid resources" },
  { id: "paid_ok", label: "Paid courses are acceptable" },
  { id: "university", label: "University or recognised certification programmes" },
  { id: "no_preference", label: "No preference" },
];

const LEARNING_APPROACHES = [
  { id: "concepts_first", label: "Learn concepts first, then practise" },
  { id: "projects_first", label: "Build projects while learning" },
  { id: "structured", label: "Follow structured lessons and exercises" },
  { id: "balanced", label: "A balanced combination" },
];

const CAREER_OBJECTIVES = [
  { id: "job_ready", label: "Become job-ready for an entry-level role" },
  { id: "career_transition", label: "Transition from another career" },
  { id: "improve_skills", label: "Improve existing professional skills" },
  { id: "specific_job", label: "Prepare for a specific job opportunity" },
  { id: "portfolio", label: "Build a portfolio" },
  { id: "explore", label: "Explore whether a career suits me" },
];

export default function Roadmap() {
  const [targetRole, setTargetRole] = useState("");
  const [weeklyHours, setWeeklyHours] = useState(10);
  const [weeks, setWeeks] = useState(12);
  const [sector, setSector] = useState("Technology");
  const [experienceLevel, setExperienceLevel] = useState("");
  const [learningPreferences, setLearningPreferences] = useState<string[]>([]);
  const [resourcePreference, setResourcePreference] = useState("no_preference");
  const [learningApproach, setLearningApproach] = useState("balanced");
  const [careerObjective, setCareerObjective] = useState("explore");
  const [existingSkills, setExistingSkills] = useState("");
  const [difficultAreas, setDifficultAreas] = useState("");
  const [targetCompany, setTargetCompany] = useState("");
  const [additionalContext, setAdditionalContext] = useState("");
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const togglePreference = (id: string) => {
    setLearningPreferences((prev) =>
      prev.includes(id) ? prev.filter((p) => p !== id) : [...prev, id]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const preferenceList = learningPreferences.includes("combination")
        ? learningPreferences
        : learningPreferences.filter((p) => p !== "combination");

      const msgParts = [
        `Generate a personalised learning roadmap for "${targetRole}"`,
        `in the ${sector} sector.`,
        `I can commit ${weeklyHours} hours/week over ${weeks} weeks.`,
        `My experience level is ${experienceLevel || "not specified"}.`,
        `My learning preferences are: ${preferenceList.join(", ") || "not specified"}.`,
        `My preferred resources are: ${resourcePreference.replace(/_/g, " ")}.`,
        `My learning approach is: ${learningApproach.replace(/_/g, " ")}.`,
        `My career objective is: ${careerObjective.replace(/_/g, " ")}.`,
        existingSkills ? `My existing skills: ${existingSkills}.` : "",
        difficultAreas ? `Areas I find difficult: ${difficultAreas}.` : "",
        targetCompany ? `Target company: ${targetCompany}.` : "",
        additionalContext ? `Additional context: ${additionalContext}.` : "",
      ];
      const msg = msgParts.filter(Boolean).join(" ");

      const res = await api.chat(
        msg,
        undefined,
        localStorage.getItem("career-compass-model") || "gpt-4o-mini",
        {
          name: "roadmap",
          args: {
            target_role: targetRole,
            target_sector: sector,
            weekly_hours: weeklyHours,
            duration_weeks: weeks,
            experience_level: experienceLevel || undefined,
            learning_preferences: preferenceList.length ? preferenceList : undefined,
            resource_preference: resourcePreference || undefined,
            learning_approach: learningApproach || undefined,
            career_objective: careerObjective || undefined,
            existing_skills: existingSkills || undefined,
            difficult_areas: difficultAreas || undefined,
            target_company: targetCompany || undefined,
            additional_context: additionalContext || undefined,
          },
        },
      );
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Roadmap generation failed");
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
            <MapPin size={20} />
          </div>
          <h1 className="text-2xl font-bold text-cc-text">Personalised learning roadmap</h1>
        </div>

        {error && (
          <div className="mb-4 rounded-xl border-cc-danger/20 bg-cc-danger/10 p-4 text-cc-danger text-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="card space-y-6">
          <div>
            <label className="block text-sm font-medium text-cc-text-secondary mb-2">
              Target role <span className="text-cc-danger">*</span>
            </label>
            <input
              className="input"
              required
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder="e.g. AI Engineer, Data Analyst, UX Designer"
            />
          </div>

          <div className="grid md:grid-cols-3 gap-4">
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
                Hours per week
              </label>
              <input
                className="input"
                type="number"
                min="1"
                max="40"
                value={weeklyHours}
                onChange={(e) => setWeeklyHours(Number(e.target.value) || 10)}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-2">
                Duration (weeks)
              </label>
              <input
                className="input"
                type="number"
                min="1"
                max="52"
                value={weeks}
                onChange={(e) => setWeeks(Number(e.target.value) || 12)}
              />
            </div>
          </div>

          <fieldset className="border border-cc-border rounded-xl p-4">
            <legend className="px-2 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
              Your experience
            </legend>
            <div className="grid md:grid-cols-2 gap-3 mt-3">
              {EXPERIENCE_LEVELS.map((level) => (
                <label key={level.id} className="cursor-pointer block">
                  <input
                    className="peer sr-only"
                    type="radio"
                    name="experienceLevel"
                    value={level.id}
                    checked={experienceLevel === level.id}
                    onChange={() => setExperienceLevel(level.id)}
                  />
                  <span className={`btn w-full text-left ${experienceLevel === level.id ? "border-cc-primary bg-cc-primary-light text-cc-primary" : ""}`}>
                    {level.label}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="border border-cc-border rounded-xl p-4">
            <legend className="px-2 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
              How you like to learn
            </legend>
            <div className="grid md:grid-cols-3 gap-3 mt-3">
              {LEARNING_PREFERENCES.map((pref) => {
                const selected = learningPreferences.includes(pref.id);
                return (
                  <label key={pref.id} className="cursor-pointer block">
                    <input
                      className="peer sr-only"
                      type="checkbox"
                      name="learningPreferences"
                      value={pref.id}
                      checked={selected}
                      onChange={() => togglePreference(pref.id)}
                    />
                    <span className={`btn w-full text-left ${selected ? "border-cc-primary bg-cc-primary-light text-cc-primary" : ""}`}>
                      {pref.label}
                    </span>
                  </label>
                );
              })}
            </div>
            <p className="mt-3 text-xs text-cc-text-secondary">
              Select one or more. If you choose "A combination", it is kept alongside any other picks.
            </p>
          </fieldset>

          <div className="grid md:grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-2">
                Preferred resources
              </label>
              <select
                className="input"
                value={resourcePreference}
                onChange={(e) => setResourcePreference(e.target.value)}
              >
                {RESOURCE_PREFERENCES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-2">
                Learning approach
              </label>
              <select
                className="input"
                value={learningApproach}
                onChange={(e) => setLearningApproach(e.target.value)}
              >
                {LEARNING_APPROACHES.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-cc-text-secondary mb-2">
                Career objective
              </label>
              <select
                className="input"
                value={careerObjective}
                onChange={(e) => setCareerObjective(e.target.value)}
              >
                {CAREER_OBJECTIVES.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <fieldset className="border border-cc-border rounded-xl p-4">
            <legend className="px-2 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
              Additional context (optional)
            </legend>
            <div className="grid md:grid-cols-2 gap-4 mt-3">
              <div>
                <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                  Existing skills and technologies
                </label>
                <textarea
                  className="input"
                  rows={2}
                  value={existingSkills}
                  onChange={(e) => setExistingSkills(e.target.value)}
                  placeholder="e.g. Python, SQL, project management…"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                  Areas you find difficult
                </label>
                <textarea
                  className="input"
                  rows={2}
                  value={difficultAreas}
                  onChange={(e) => setDifficultAreas(e.target.value)}
                  placeholder="e.g. system design, deployment…"
                />
              </div>
            </div>
            <div className="mt-3">
              <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                Target company or job description (optional)
              </label>
              <input
                className="input"
                value={targetCompany}
                onChange={(e) => setTargetCompany(e.target.value)}
                placeholder="e.g. a specific role you are applying for"
              />
            </div>
            <div className="mt-3">
              <label className="block text-sm font-medium text-cc-text-secondary mb-1">
                Any other constraints or preferences
              </label>
              <textarea
                className="input"
                rows={2}
                value={additionalContext}
                onChange={(e) => setAdditionalContext(e.target.value)}
                placeholder="e.g. no budget for courses, need weekend-friendly plan…"
              />
            </div>
          </fieldset>

          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading}
          >
            {loading ? "Generating roadmap…" : "Generate my roadmap"}
          </button>
        </form>

        {result && <WorkflowResult response={result} />}
      </div>
    </div>
  );
}
