import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/context/ThemeContext";

export function ThemeToggle() {
  const { resolvedMode, toggleTheme } = useTheme();

  const icon = resolvedMode === "dark" ? <Sun size={20} /> : <Moon size={20} />;
  const title = resolvedMode === "dark" ? "Switch to light theme" : "Switch to dark theme";

  return (
    <button
      onClick={toggleTheme}
      className="btn btn-icon"
      title={title}
      aria-label={title}
      aria-pressed={resolvedMode === "dark"}
    >
      {icon}
      <span className="sr-only">{title}</span>
    </button>
  );
}
