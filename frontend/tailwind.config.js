/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#f0fdf4",
          100: "#dcfce7",
          500: "#10b981",
          600: "#059669",
          900: "#047857",
        },
        cc: {
          bg: "var(--cc-bg)",
          surface: "var(--cc-surface)",
          "surface-hover": "var(--cc-surface-hover)",
          text: "var(--cc-text)",
          "text-secondary": "var(--cc-text-secondary)",
          primary: "var(--cc-primary)",
          "on-primary": "var(--cc-on-primary)",
          "primary-hover": "var(--cc-primary-hover)",
          "primary-light": "var(--cc-primary-light)",
          border: "var(--cc-border)",
          accent: "var(--cc-accent)",
          danger: "var(--cc-danger)",
        },
      },
      borderRadius: {
        xl: "0.75rem",
        "2xl": "1rem",
      },
      boxShadow: {
        sm: "var(--cc-shadow-sm)",
        md: "var(--cc-shadow-md)",
        lg: "var(--cc-shadow-lg)",
      },
      transitionTimingFunction: {
        smooth: "cubic-bezier(0.4, 0, 0.2, 1)",
      },
    },
  },
  plugins: [],
}
