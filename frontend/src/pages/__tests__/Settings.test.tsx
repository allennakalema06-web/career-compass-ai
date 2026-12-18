import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Settings from "@/pages/Settings";
import { api } from "@/lib/api";
import type { UserSettings } from "@/types";

vi.mock("@/components/Navbar", () => ({ Navbar: () => null }));
vi.mock("@/context/ThemeContext", () => ({
  useTheme: () => ({ mode: "system", setMode: vi.fn() }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    listModels: vi.fn(),
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
    deleteAccount: vi.fn(),
  },
}));

const mockListModels = vi.mocked(api.listModels);
const mockGetSettings = vi.mocked(api.getSettings);
const mockUpdateSettings = vi.mocked(api.updateSettings);

const localStorageStore = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (key: string) => localStorageStore.get(key) ?? null,
    setItem: (key: string, value: string) => localStorageStore.set(key, value),
    removeItem: (key: string) => localStorageStore.delete(key),
    clear: () => localStorageStore.clear(),
  },
});

const modelsFixture = {
  models: [
    { id: "gpt-4o-mini", name: "GPT-4o Mini", default: true },
    { id: "gpt-4o", name: "GPT-4o", default: false },
  ],
  default: "gpt-4o-mini",
};

describe("Settings", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("loads and displays persisted settings from the backend without using localStorage", async () => {
    localStorage.setItem("career-compass-model", "gpt-4o-mini");
    mockListModels.mockResolvedValue(modelsFixture);
    mockGetSettings.mockResolvedValue({
      default_model: "gpt-4o",
      temperature: 0.7,
      max_tokens: 1500,
    });

    render(<Settings />);

    expect(screen.getByText("Loading settings…")).toBeInTheDocument();

    await waitFor(() =>
      expect(screen.getByLabelText("Default model")).toHaveValue("gpt-4o")
    );
    expect(screen.getByLabelText("Temperature")).toHaveValue(0.7);
    expect(screen.getByLabelText("Max tokens")).toHaveValue(1500);
    expect(mockGetSettings).toHaveBeenCalledTimes(1);
  });

  it("saves updated settings via backend API and shows Saved only after confirmation", async () => {
    mockListModels.mockResolvedValue(modelsFixture);
    mockGetSettings.mockResolvedValue({
      default_model: "gpt-4o-mini",
      temperature: 0.2,
      max_tokens: 2500,
    });

    let resolveSave!: (value: UserSettings) => void;
    mockUpdateSettings.mockImplementation(
      () =>
        new Promise<UserSettings>((resolve) => {
          resolveSave = resolve;
        })
    );

    render(<Settings />);
    await waitFor(() =>
      expect(screen.getByLabelText("Default model")).toHaveValue("gpt-4o-mini")
    );

    fireEvent.change(screen.getByLabelText("Default model"), {
      target: { value: "gpt-4o" },
    });
    fireEvent.change(screen.getByLabelText("Temperature"), {
      target: { value: "0.8" },
    });
    fireEvent.change(screen.getByLabelText("Max tokens"), {
      target: { value: "1800" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    expect(mockUpdateSettings).toHaveBeenCalledWith({
      default_model: "gpt-4o",
      temperature: 0.8,
      max_tokens: 1800,
    });
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();

    resolveSave({
      default_model: "gpt-4o",
      temperature: 0.8,
      max_tokens: 1800,
    });

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Saved.")
    );
    expect(localStorage.getItem("career-compass-model")).toBeNull();
  });

  it("displays backend validation errors and does not show Saved", async () => {
    mockListModels.mockResolvedValue(modelsFixture);
    mockGetSettings.mockResolvedValue({
      default_model: "gpt-4o-mini",
      temperature: 0.2,
      max_tokens: 2500,
    });
    mockUpdateSettings.mockRejectedValue(
      new Error(
        JSON.stringify({
          detail: [{ msg: "Value error, Temperature must be between 0.0 and 2.0." }],
        })
      )
    );

    render(<Settings />);
    await waitFor(() =>
      expect(screen.getByLabelText("Temperature")).toHaveValue(0.2)
    );

    fireEvent.change(screen.getByLabelText("Temperature"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Temperature must be between 0.0 and 2.0."
      )
    );
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
  });

  it("displays an error alert when initial settings fetch fails", async () => {
    mockListModels.mockResolvedValue(modelsFixture);
    mockGetSettings.mockRejectedValue(new Error("Authentication required."));

    render(<Settings />);

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Authentication required.")
    );
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
  });
});
