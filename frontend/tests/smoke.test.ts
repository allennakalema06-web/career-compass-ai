import { test, expect } from "@playwright/test";

test.use({ baseURL: "http://localhost:5173" });

test.beforeEach(async ({ page }) => {
  await page.route("**/api/auth/csrf", (route) => route.fulfill({ json: { csrf_token: "test-csrf" } }));
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { username: "playwright-user" } }));
});

test("signed-out user can create an account", async ({ page }) => {
  await page.unroute("**/api/auth/me");
  await page.route("**/api/auth/me", (route) => route.fulfill({ status: 401, json: { detail: "Authentication required." } }));
  await page.route("**/api/auth/register", (route) => route.fulfill({
    status: 201,
    json: { user: { username: "new-user" }, csrf_token: "authenticated-csrf" },
  }));
  await page.goto("/");
  await expect(page.getByText("Sign in to continue")).toBeVisible();
  await page.getByRole("tab", { name: "Create account" }).click();
  await page.getByLabel("Username").fill("new-user");
  await page.getByLabel("Password").fill("a-long-test-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: /Find your direction/i })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).not.toContain("careercompass_session");
});

test("landing page starts a career guidance conversation", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/CareerCompass AI/);
  await expect(page.getByRole("heading", { name: /Find your direction/i })).toBeVisible();
  await expect(page.locator("main p").first()).toContainText(/Explore career paths/i);
  await page.getByRole("link", { name: "Start a conversation" }).click();
  await page.waitForURL("**/chat");
  await expect(page.locator("h1")).toBeVisible();
});

test("theme preference supports light, dark, and system", async ({ page }) => {
  await page.goto("/settings");
  const root = page.locator("html");

  await page.getByText("Dark", { exact: true }).click();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "dark");

  await page.getByText("Light", { exact: true }).click();
  await expect(root).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "light");

  await page.emulateMedia({ colorScheme: "dark" });
  await page.getByText("System", { exact: true }).click();
  await expect(page.getByRole("radio", { name: "System" })).toBeChecked();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect.poll(() => page.evaluate(() => localStorage.getItem("career-compass-theme"))).toBe("system");
  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(root).toHaveAttribute("data-theme", "light");
});

test("primary application screens are reachable from navigation", async ({ page }) => {
  await page.goto("/dashboard");
  for (const [label, heading] of [
    ["Agent Chat", /New Conversation/i],
    ["Job Analysis", /Job description analysis/i],
    ["Skills Gap", /Skills gap analysis/i],
    ["Roadmap", /Personalised learning roadmap/i],
    ["History", /Conversation history/i],
    ["Settings", /Settings/i],
  ]) {
    await page.getByRole("link", { name: label }).click();
    await expect(page.getByRole("heading", { name: heading }).first()).toBeVisible();
  }
});
