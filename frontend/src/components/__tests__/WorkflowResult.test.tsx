import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WorkflowResult } from "@/components/WorkflowResult";
import { api } from "@/lib/api";
import type { ChatResponse } from "@/types";

vi.mock("@/lib/api", () => ({
  api: { approve: vi.fn() },
}));

const pendingResponse: ChatResponse = {
  response: "Draft result for review.",
  conversation_id: "conversation-1",
  workflow_id: "workflow-1",
  status: "approval_pending",
  tool_calls: [],
  approval_required: true,
  approval_payload: { workflow_id: "workflow-1", conversation_id: "conversation-1" },
};

describe("WorkflowResult", () => {
  beforeEach(() => vi.clearAllMocks());

  it("keeps pending review visible after revision and closes only after approval", async () => {
    vi.mocked(api.approve)
      .mockResolvedValueOnce({
        ...pendingResponse,
        response: "Revised result that uses the feedback.",
      })
      .mockResolvedValueOnce({
        ...pendingResponse,
        response: "Revised result that uses the feedback.",
        status: "approved",
        approval_required: false,
        approval_payload: null,
      });
    render(<WorkflowResult response={pendingResponse} />);

    fireEvent.change(screen.getByLabelText(/revision notes/i), {
      target: { value: "Make the plan beginner friendly." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Revise" }));
    expect(await screen.findByText("Revised result that uses the feedback.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(api.approve).toHaveBeenLastCalledWith({
      conversation_id: "conversation-1",
      workflow_id: "workflow-1",
      decision: "revise",
      revision_notes: "Make the plan beginner friendly.",
    });

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Approved and saved."));
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
  });

  it("renders completed responses without approval controls", () => {
    render(
      <WorkflowResult
        response={{
          ...pendingResponse,
          status: "completed",
          approval_required: false,
          approval_payload: null,
        }}
      />,
    );
    expect(screen.getByText("Draft result for review.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("renders optional framework suggestions separately", () => {
    render(
      <WorkflowResult
        response={{
          ...pendingResponse,
          tool_calls: [
            {
              tool_name: "analyze_skills_gap",
              result: {
                optional_framework_suggestions: [
                  { competency: "Authentication and authorization" },
                  { competency: "Automated testing with pytest" },
                ],
              },
            },
          ],
        }}
      />,
    );
    expect(screen.getByLabelText("Optional framework suggestions")).toBeInTheDocument();
    expect(screen.getByText("Authentication and authorization")).toBeInTheDocument();
    expect(screen.getByText("Automated testing with pytest")).toBeInTheDocument();
  });
});
