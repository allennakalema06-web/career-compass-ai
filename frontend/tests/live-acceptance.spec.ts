import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

async function ensureSignedIn(page: import("@playwright/test").Page) {
  await page.goto("/");
  const signedOut = page.getByText("Sign in to continue");
  const landingHeading = page.getByRole("heading", { name: /Find your direction/i });
  await expect.poll(async () =>
    await signedOut.isVisible().catch(() => false) || await landingHeading.isVisible().catch(() => false),
  ).toBeTruthy();
  if (await signedOut.isVisible().catch(() => false)) {
    await page.getByRole("tab", { name: "Create account" }).click();
    await page.getByLabel("Username").fill(`cc-e2e-${randomUUID()}`);
    await page.getByLabel("Password").fill(`synthetic-${randomUUID()}-password`);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(landingHeading).toBeVisible();
  }
}

test.skip(
  process.env.CAREERCOMPASS_LIVE_ACCEPTANCE !== "1",
  "Set CAREERCOMPASS_LIVE_ACCEPTANCE=1 to run real-model acceptance checks.",
);

test("live job, skills-gap, and roadmap approval workflows", async ({ page }) => {
  test.setTimeout(600_000);
  const apiResponses: Array<{ workflow: string; status: string }> = [];
  const waitForJson = async (urlSuffix: string, method: string) => {
    const response = await page.waitForResponse(
      (candidate) =>
        candidate.url().endsWith(urlSuffix) && candidate.request().method() === method,
      { timeout: 180_000 },
    );
    if (!response.ok()) {
      const body = await response.json().catch(() => ({}));
      const detail = JSON.stringify(body).replace(/sk-[A-Za-z0-9_-]+|Bearer\s+\S+/gi, "[redacted]");
      throw new Error(`${method} ${urlSuffix} returned ${response.status()}: ${detail}`);
    }
    return response.json();
  };

  await ensureSignedIn(page);
  await page.goto("/job-analysis");
  await page.getByRole("textbox").nth(0).fill(
    "Junior Data Analyst. Build SQL reports, analyze customer trends, and present findings. Requires SQL, spreadsheets, basic Python, and clear communication. No prior analytics job experience required.",
  );
  await page.getByRole("textbox").nth(1).fill(
    "Synthetic test profile: retail supervisor with spreadsheet experience and introductory Python coursework.",
  );
  const jobPendingResponse = waitForJson("/api/chat", "POST");
  await page.getByRole("button", { name: "Analyze job description" }).click();
  const jobPending = await jobPendingResponse;
  expect(jobPending.status).toBe("approval_pending");
  expect(jobPending.workflow_id).toBeTruthy();
  expect(jobPending.tool_calls[0].tool_name).toBe("analyze_job_description");
  expect(jobPending.response.trim().length).toBeGreaterThan(50);
  await expect(page.getByRole("heading", { name: "Review your proposed result" })).toBeVisible();
  const jobApprovalResponse = waitForJson("/api/approve", "POST");
  await page.getByRole("button", { name: "Approve" }).click();
  const jobApproved = await jobApprovalResponse;
  expect(jobApproved.status).toBe("approved");
  expect(jobApproved.workflow_id).toBe(jobPending.workflow_id);
  await expect(page.getByRole("status").getByText("Approved and saved.")).toBeVisible();
  apiResponses.push({ workflow: "job_analysis", status: jobApproved.status });

  await page.goto("/skills-gap");
  await page.getByRole("textbox").nth(0).fill("Junior Data Analyst");
  await page.getByRole("textbox").nth(1).fill(
    "Retail operations, Excel, customer service, introductory Python",
  );
  const skillsPendingResponse = waitForJson("/api/chat", "POST");
  await page.getByRole("button", { name: "Analyze skills gap" }).click();
  const skillsPending = await skillsPendingResponse;
  expect(skillsPending.status).toBe("approval_pending");
  expect(skillsPending.tool_calls[0].tool_name).toBe("analyze_skills_gap");
  expect(skillsPending.response.trim().length).toBeGreaterThan(50);
  await expect(page.getByRole("button", { name: "Revise" })).toBeVisible();
  await page.getByLabel("Revision notes (optional)").fill(
    "Add a section titled Beginner-friendly first steps with a practical SQL exercise.",
  );
  const revisedResponse = waitForJson("/api/approve", "POST");
  await page.getByRole("button", { name: "Revise" }).click();
  const skillsRevised = await revisedResponse;
  expect(skillsRevised.status).toBe("approval_pending");
  expect(skillsRevised.workflow_id).toBe(skillsPending.workflow_id);
  expect(skillsRevised.response).not.toBe(skillsPending.response);
  expect(skillsRevised.response).toMatch(/beginner[- ]friendly first steps/i);
  await expect(page.getByRole("heading", { name: "Review your proposed result" })).toBeVisible();
  const skillsApprovalResponse = waitForJson("/api/approve", "POST");
  await page.getByRole("button", { name: "Approve" }).click();
  const skillsApproved = await skillsApprovalResponse;
  expect(skillsApproved.status).toBe("approved");
  expect(skillsApproved.workflow_id).toBe(skillsPending.workflow_id);
  await expect(page.getByRole("status").getByText("Approved and saved.")).toBeVisible();
  apiResponses.push({ workflow: "skills_gap", status: skillsApproved.status });

  await page.goto("/roadmap");
  await page.getByRole("textbox").nth(0).fill("Junior Data Analyst");
  await page.getByRole("spinbutton").nth(0).fill("4");
  await page.getByRole("spinbutton").nth(1).fill("6");
  const roadmapPendingResponse = waitForJson("/api/chat", "POST");
  await page.getByRole("button", { name: "Generate roadmap" }).click();
  const roadmapPending = await roadmapPendingResponse;
  expect(roadmapPending.status).toBe("approval_pending");
  expect(roadmapPending.tool_calls[0].tool_name).toBe("generate_learning_roadmap");
  expect(roadmapPending.response.trim().length).toBeGreaterThan(50);
  await expect(page.getByRole("heading", { name: "Review your proposed result" })).toBeVisible();
  const roadmapApprovalResponse = waitForJson("/api/approve", "POST");
  await page.getByRole("button", { name: "Reject" }).click();
  const roadmapRejected = await roadmapApprovalResponse;
  expect(roadmapRejected.status).toBe("rejected");
  expect(roadmapRejected.workflow_id).toBe(roadmapPending.workflow_id);
  await expect(page.getByRole("status").getByText("This proposal was not saved.")).toBeVisible();
  const messagesResponse = await page.request.get(
    `http://localhost:8001/api/conversations/${roadmapPending.conversation_id}/messages`,
  );
  expect(messagesResponse.ok()).toBeTruthy();
  const roadmapMessages = await messagesResponse.json();
  expect(roadmapMessages.map((message: { role: string }) => message.role)).toEqual(["user"]);
  apiResponses.push({ workflow: "roadmap", status: roadmapRejected.status });

  expect(apiResponses).toEqual([
    { workflow: "job_analysis", status: "approved" },
    { workflow: "skills_gap", status: "approved" },
    { workflow: "roadmap", status: "rejected" },
  ]);
  console.log(`Live-model UI workflow outcomes: ${JSON.stringify(apiResponses)}`);
});

test("live streamed chat keeps approval visible and resumes the matching workflow", async ({ page }) => {
  test.skip(
    process.env.CAREERCOMPASS_LIVE_ACCEPTANCE !== "1",
    "Set CAREERCOMPASS_LIVE_ACCEPTANCE=1 to run real-model acceptance checks.",
  );
  test.setTimeout(240_000);
  await ensureSignedIn(page);
  await page.goto("/chat");
  await page.getByRole("textbox").fill(
    "Give me three practical first steps for moving from retail supervision into data analytics.",
  );
  const streamedResponse = page.waitForResponse(
    (candidate) =>
      candidate.url().endsWith("/api/chat/stream") && candidate.request().method() === "POST",
    { timeout: 180_000 },
  );
  await page.getByRole("button", { name: "Send" }).click();
  const stream = await streamedResponse;
  expect(stream.ok).toBeTruthy();
  const events = (await stream.text())
    .split("\n\n")
    .filter((chunk) => chunk.startsWith("data: "))
    .map((chunk) => JSON.parse(chunk.slice(6)) as {
      type: string;
      status?: string;
      content?: string;
      workflow_id?: string;
      conversation_id?: string;
      approval_payload?: Record<string, unknown> | null;
    });
  expect(events.some((event) => event.type === "token" && event.content)).toBeTruthy();
  const complete = events.find((event) => event.type === "complete");
  expect(complete?.status).toBe("approval_pending");
  expect(complete?.workflow_id).toBeTruthy();
  expect(complete?.conversation_id).toBeTruthy();
  expect(complete?.approval_payload?.workflow_id).toBe(complete?.workflow_id);
  await expect(page.getByRole("heading", { name: "Human approval required" })).toBeVisible();

  const approvalResponse = page.waitForResponse(
    (candidate) =>
      candidate.url().endsWith("/api/approve") && candidate.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Approve" }).click();
  const approval = await approvalResponse;
  expect(approval.ok()).toBeTruthy();
  const decision = await approval.json();
  expect(decision.status).toBe("approved");
  expect(decision.workflow_id).toBe(complete?.workflow_id);
  expect(decision.conversation_id).toBe(complete?.conversation_id);
  await expect(page.getByRole("heading", { name: "Human approval required" })).toHaveCount(0);
  console.log("Live streamed chat workflow outcome: approved on the matching conversation/workflow.");
});
