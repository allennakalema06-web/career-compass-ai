import { Link, useNavigate } from "react-router-dom";
import { Compass } from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuth } from "@/context/AuthContext";

export function Navbar() {
  const navigate = useNavigate();
  const { logout, user } = useAuth();

  return (
    <nav className="border-b border-cc-border bg-cc-bg/80 backdrop-blur-md sticky top-0 z-50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-14">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-cc-primary flex items-center justify-center text-cc-on-primary text-lg">
              <Compass size={20} />
            </div>
            <Link to="/" className="font-bold text-cc-text tracking-tight">
              CareerCompass AI
            </Link>
          </div>
          <div className="hidden md:flex items-center gap-6">
            <NavLink to="/dashboard" label="Dashboard" />
            <NavLink to="/chat" label="Agent Chat" />
            <NavLink to="/job-analysis" label="Job Analysis" />
            <NavLink to="/skills-gap" label="Skills Gap" />
            <NavLink to="/roadmap" label="Roadmap" />
            <NavLink to="/history" label="History" />
            <NavLink to="/settings" label="Settings" />
          </div>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <span className="hidden lg:inline text-xs text-cc-text-secondary">{user?.username}</span>
            <button onClick={() => void logout()} className="btn btn-secondary" aria-label="Sign out">Sign out</button>
            <button
              onClick={() => navigate("/")}
              className="btn btn-secondary"
            >
              New session
            </button>
          </div>
        </div>
      </div>
    </nav>
  );
}

function NavLink({ to, label }: { to: string; label: string }) {
  return (
    <Link
      to={to}
      className="text-sm font-medium text-cc-text-secondary hover:text-cc-primary transition-colors"
    >
      {label}
    </Link>
  );
}
