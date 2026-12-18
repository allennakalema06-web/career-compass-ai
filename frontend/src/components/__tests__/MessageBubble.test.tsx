import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MessageBubble } from "@/components/MessageBubble";
import type { ChatMessage } from "@/types";

Object.defineProperty(navigator, "clipboard", {
  value: { writeText: vi.fn() },
  configurable: true,
});

const baseMessage: ChatMessage = {
  id: "m1",
  role: "assistant",
  content: "Here is your career advice.",
};

const onCopy = vi.fn();
const onReadAloud = vi.fn();
const onRegenerate = vi.fn();
const onEdit = vi.fn();
const onRetry = vi.fn();
const onFeedback = vi.fn();
const onDelete = vi.fn();

describe("MessageBubble actions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("assistant message renders all actions underneath the message", () => {
    render(
      <MessageBubble
        message={baseMessage}
        isLast={true}
        onCopy={onCopy}
        onReadAloud={onReadAloud}
        onRegenerate={onRegenerate}
        onEdit={onEdit}
        onRetry={onRetry}
        onFeedback={onFeedback}
        onDelete={onDelete}
        conversationId="c1"
      />
    );

    expect(screen.getByText("Here is your career advice.")).toBeInTheDocument();

    const copy = screen.getByTitle("Copy response");
    const readAloud = screen.getByTitle("Read response aloud");
    const regenerate = screen.getByTitle("Regenerate response");
    const more = screen.getByTitle("More actions");

    // Actions live below the message in document order.
    const message = screen.getByText("Here is your career advice.");
    expect(message.compareDocumentPosition(copy) & Node.DOCUMENT_POSITION_FOLLOWING).toBeGreaterThan(0);
    expect(message.compareDocumentPosition(readAloud) & Node.DOCUMENT_POSITION_FOLLOWING).toBeGreaterThan(0);
    expect(message.compareDocumentPosition(regenerate) & Node.DOCUMENT_POSITION_FOLLOWING).toBeGreaterThan(0);
    expect(message.compareDocumentPosition(more) & Node.DOCUMENT_POSITION_FOLLOWING).toBeGreaterThan(0);

    fireEvent.click(copy);
    expect(onCopy).toHaveBeenCalledWith("Here is your career advice.");
  });

  it("user message renders only copy underneath the message", () => {
    render(
      <MessageBubble
        message={{
          ...baseMessage,
          id: "m2",
          role: "user",
          content: "Hello there.",
        }}
        isLast={true}
        onCopy={onCopy}
        onReadAloud={onReadAloud}
        onRegenerate={onRegenerate}
        onEdit={onEdit}
        onRetry={onRetry}
        onFeedback={onFeedback}
        onDelete={onDelete}
        conversationId="c1"
      />
    );

    expect(screen.queryByTitle("Read response aloud")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Regenerate response")).not.toBeInTheDocument();
    expect(screen.getByTitle("Copy message")).toBeInTheDocument();
  });

  it("non-last assistant message omits regenerate", () => {
    render(
      <MessageBubble
        message={baseMessage}
        isLast={false}
        onCopy={onCopy}
        onReadAloud={onReadAloud}
        onRegenerate={onRegenerate}
        onEdit={onEdit}
        onRetry={onRetry}
        onFeedback={onFeedback}
        onDelete={onDelete}
        conversationId="c1"
      />
    );

    expect(screen.queryByTitle("Regenerate response")).not.toBeInTheDocument();
  });
});
