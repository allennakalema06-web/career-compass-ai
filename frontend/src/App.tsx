import { lazy, Suspense } from "react";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { ThemeProvider } from "@/context/ThemeContext";
import { AuthProvider } from "@/context/AuthContext";
import { AuthGate } from "@/components/AuthGate";

const Landing = lazy(() => import("@/pages/Landing"));
const Dashboard = lazy(() => import("@/pages/Dashboard"));
const ChatPage = lazy(() => import("@/pages/Chat"));
const JobAnalysis = lazy(() => import("@/pages/JobAnalysis"));
const SkillsGap = lazy(() => import("@/pages/SkillsGap"));
const Roadmap = lazy(() => import("@/pages/Roadmap"));
const History = lazy(() => import("@/pages/History"));
const Settings = lazy(() => import("@/pages/Settings"));

function RouteLoading() {
  return (
    <div className="min-h-screen bg-cc-bg p-8 text-cc-text" role="status">
      Loading page…
    </div>
  );
}

const router = createBrowserRouter([
  { path: "/", element: <Suspense fallback={<RouteLoading />}><Landing /></Suspense> },
  { path: "/dashboard", element: <Suspense fallback={<RouteLoading />}><Dashboard /></Suspense> },
  { path: "/chat", element: <Suspense fallback={<RouteLoading />}><ChatPage /></Suspense> },
  { path: "/job-analysis", element: <Suspense fallback={<RouteLoading />}><JobAnalysis /></Suspense> },
  { path: "/skills-gap", element: <Suspense fallback={<RouteLoading />}><SkillsGap /></Suspense> },
  { path: "/roadmap", element: <Suspense fallback={<RouteLoading />}><Roadmap /></Suspense> },
  { path: "/history", element: <Suspense fallback={<RouteLoading />}><History /></Suspense> },
  { path: "/settings", element: <Suspense fallback={<RouteLoading />}><Settings /></Suspense> },
]);

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider><AuthGate><RouterProvider router={router} /></AuthGate></AuthProvider>
    </ThemeProvider>
  );
}
