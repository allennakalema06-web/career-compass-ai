import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ApproveRequest, ChatResponse } from "@/types";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";

export function WorkflowResult({ response }: { response: ChatResponse }) {
  const [current, setCurrent] = useState(response);
  const [revisionNotes, setRevisionNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pending = current.status === "approval_pending";
  const optionalSuggestions = current.tool_calls
    .flatMap((call) => {
      const result = call.result as Record<string, unknown> | undefined;
      const suggestions = result?.optional_framework_suggestions;
      return Array.isArray(suggestions) ? suggestions : [];
    })
    .filter((suggestion): suggestion is Record<string, unknown> =>
      typeof suggestion === "object" && suggestion !== null
    );

  useEffect(() => {
    setCurrent(response);
    setRevisionNotes("");
    setError(null);
  }, [response]);

  const decide = async (decision: ApproveRequest["decision"]) => {
    if (!current.workflow_id) {
      setError("This approval is missing its workflow identifier. Please submit the request again.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const updated = await api.approve({
        conversation_id: current.conversation_id,
        workflow_id: current.workflow_id,
        decision,
        ...(decision === "revise" && { revision_notes: revisionNotes }),
      });
      setCurrent(updated);
      if (updated.status !== "approval_pending") setRevisionNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update this proposal.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="mt-6 card" aria-live="polite">
      <h2 className="font-semibold text-cc-text mb-3">
        {pending ? "Review your proposed result" : current.status === "rejected" ? "Proposal rejected" : "Result"}
      </h2>
      <MarkdownRenderer className="prose prose-sm max-w-none text-cc-text">
        {current.response}
      </MarkdownRenderer>
      {optionalSuggestions.length > 0 && (
        <div className="mt-4 rounded-lg border border-cc-border p-3" aria-label="Optional framework suggestions">
          <h3 className="font-semibold text-cc-text mb-2">Optional framework suggestions</h3>
          <ul className="list-disc pl-5 text-sm text-cc-text-secondary space-y-1">
            {optionalSuggestions.map((suggestion, index) => (
              <li key={String(suggestion.competency ?? index)}>
                {String(suggestion.competency ?? "Optional development area")}
              </li>
            ))}
          </ul>
        </div>
      )}
      {pending && (
        <div className="mt-5 border-t border-cc-border pt-4">
          <p className="text-sm text-cc-text-secondary mb-3">
            Review this result before it is saved to your conversation.
          </p>
          <label className="block text-sm font-medium text-cc-text-secondary mb-2" htmlFor="workflow-revision-notes">
            Revision notes (optional)
          </label>
          <textarea
            id="workflow-revision-notes"
            className="input min-h-20 mb-3"
            value={revisionNotes}
            onChange={(event) => setRevisionNotes(event.target.value)}
            placeholder="What should change?"
          />
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" onClick={() => decide("approve")} disabled={submitting}>
              Approve
            </button>
            <button className="btn btn-secondary" onClick={() => decide("revise")} disabled={submitting || !revisionNotes.trim()}>
              Revise
            </button>
            <button className="btn btn-secondary" onClick={() => decide("reject")} disabled={submitting}>
              Reject
            </button>
          </div>
        </div>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-cc-danger">{error}</p>}
      {current.status === "approved" && <p role="status" className="mt-3 text-sm text-cc-primary">Approved and saved.</p>}
      {current.status === "rejected" && <p role="status" className="mt-3 text-sm text-cc-text-secondary">This proposal was not saved.</p>}
    </section>
  );
}
