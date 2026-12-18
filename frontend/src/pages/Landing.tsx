import { Link } from "react-router-dom";
import { Compass } from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";

export default function Landing() {
  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-cc-border bg-cc-bg/80 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary text-lg">
              <Compass size={20} />
            </div>
            <Link to="/" className="font-bold text-cc-text tracking-tight">
              CareerCompass AI
            </Link>
          </div>
          <nav className="hidden md:flex items-center gap-6">
            <Link
              to="/chat"
              className="text-sm font-medium text-cc-text-secondary hover:text-cc-primary transition-colors"
            >
              Agent chat
            </Link>
            <Link
              to="/job-analysis"
              className="text-sm font-medium text-cc-text-secondary hover:text-cc-primary transition-colors"
            >
              Job analysis
            </Link>
            <Link
              to="/skills-gap"
              className="text-sm font-medium text-cc-text-secondary hover:text-cc-primary transition-colors"
            >
              Skills gap
            </Link>
            <Link
              to="/roadmap"
              className="text-sm font-medium text-cc-text-secondary hover:text-cc-primary transition-colors"
            >
              Roadmap
            </Link>
          </nav>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link
              to="/chat"
              className="btn btn-primary"
            >
              Get started
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="aurora-hero text-center mb-16 rounded-3xl px-4 py-14 sm:px-10">
          <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-cc-primary-light text-cc-primary text-xs font-semibold">
            <span className="w-2 h-2 rounded-full bg-cc-primary"></span>
            Career guidance, powered by AI
          </span>
          <h1 className="mt-6 text-4xl sm:text-5xl font-bold text-cc-text text-balance tracking-tight">
            Find your direction. Build your future.
          </h1>
          <p className="mt-4 text-lg text-cc-text-secondary max-w-2xl mx-auto leading-relaxed">
            Explore career paths, understand what employers need, and build a
            practical learning roadmap with clear, grounded guidance at every step.
          </p>
          <div className="mt-8 flex flex-col sm:flex-row items-center justify-center gap-4">
            <Link
              to="/chat"
              className="btn btn-primary px-8 py-3 text-base"
            >
              Start a conversation
            </Link>
            <Link
              to="/job-analysis"
              className="btn btn-outline px-8 py-3 text-base"
            >
              Explore features
            </Link>
          </div>
        </div>

        <div className="mt-16">
          <h2 className="text-2xl font-bold text-cc-text mb-8 text-center">
            Make your next career move with confidence
          </h2>
          <div className="grid md:grid-cols-3 gap-6">
            {[1, 2, 3, 4, 5].map((i) => (
              <div
                key={i}
                className="card p-6 hover:border-cc-accent transition-colors"
              >
                <div className="w-10 h-10 rounded-xl bg-cc-primary-light flex items-center justify-center text-cc-primary mb-4">
                  <Compass size={20} />
                </div>
                <h3 className="font-semibold text-cc-text mb-2">
                  {i === 1 ? "AI career guidance" : i === 2 ? "Job opportunity analysis" : i === 3 ? "Skills gap analysis" : i === 4 ? "Personalised learning roadmaps" : "Your decisions stay yours"}
                </h3>
                <p className="text-sm text-cc-text-secondary leading-relaxed">
                  {i === 1
                    ? "Explore career paths, ask questions, and receive personalised guidance."
                    : i === 2
                    ? "Understand job requirements and discover how your experience matches them."
                    : i === 3
                    ? "Identify the skills you already have and those you need to develop."
                    : i === 4
                    ? "Turn your career goals into practical learning milestones."
                    : "Review, refine, and approve AI-generated recommendations before taking action."}
                </p>
              </div>
            ))}
          </div>
        </div>
      </main>

      <footer className="border-t border-cc-border bg-cc-surface py-8 mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 text-center text-sm text-cc-text-secondary">
          CareerCompass AI &middot; Your career journey, with clarity and direction.
        </div>
      </footer>
    </div>
  );
}
