import { useState, useCallback } from "react";
import { type ChatMessage } from "@/types";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";
import {
  Copy,
  CopyCheck,
  RefreshCw,
  Edit,
  ThumbsUp,
  ThumbsDown,
  Trash2,
  MoreHorizontal,
  CheckCircle2,
  Volume2,
  Code,
  X,
} from "lucide-react";

interface MessageBubbleProps {
  message: ChatMessage;
  isLast: boolean;
  onCopy: (text: string) => void;
  onReadAloud: (text: string) => void;
  onRegenerate: () => void;
  onEdit: (message: ChatMessage) => void;
  onRetry: (message: ChatMessage) => void;
  onFeedback: (messageId: string, feedback: "like" | "dislike") => void;
  onDelete: (conversationId: string) => void;
  conversationId: string;
}

export function MessageBubble({
  message,
  isLast,
  onCopy,
  onReadAloud,
  onRegenerate,
  onEdit,
  onRetry,
  onFeedback,
  onDelete,
  conversationId,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [toolResultsOpen, setToolResultsOpen] = useState(false);

  const handleCopy = useCallback(() => {
    navigator.clipboard.writeText(message.content);
    onCopy(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }, [message.content, onCopy]);

  const isUser = message.role === "user";
  const isAssistant = message.role === "assistant";

  const bubbleClasses = `rounded-xl px-3 py-2 max-w-[85%] ${
    isUser ? "bg-cc-primary text-cc-on-primary" : "bg-cc-surface border-cc-border text-cc-text"
  }`;

  const outerDivClassName = `flex gap-3 ${isUser ? "flex-row-reverse justify-end" : "justify-start"} animate-in fade-in slide-in-from-right-4 duration-300`;

  const columnClassName = `relative flex flex-col gap-1.5 ${isUser ? "items-end text-cc-on-primary" : "items-start text-cc-text"}`;

  const markdownClassName = `prose prose-sm max-w-none ${isUser ? "text-cc-on-primary" : "text-cc-text"}`;

  const dropdownClassName = `absolute z-20 w-48 rounded-xl border-cc-border bg-cc-surface shadow-lg py-2 top-0 ${
    isUser ? "right-0" : "left-0"
  }`;

  return (
    <div className={outerDivClassName}>
      <div className={columnClassName}>
        <div className={bubbleClasses}>
          <MarkdownRenderer className={markdownClassName} streaming={message.streaming}>
            {message.content}
          </MarkdownRenderer>
        </div>

        {/* Actions below each message, aligned with the bubble's start side. */}
        <div className="flex items-center gap-1.5">
          {isUser ? (
            <button
              onClick={handleCopy}
              title="Copy message"
              aria-label="Copy message"
              className="p-2.5 rounded hover:bg-cc-primary/20 text-cc-on-primary transition-colors"
            >
              {copied ? (
                <CopyCheck size={20} className="text-cc-accent" />
              ) : (
                <Copy size={20} />
              )}
            </button>
          ) : null}
          {isAssistant && (
            <>
              <button
                onClick={handleCopy}
                title="Copy response"
                aria-label="Copy response"
                className="p-2 rounded hover:bg-cc-surface-hover text-cc-text-secondary transition-colors"
              >
                {copied ? (
                  <CopyCheck size={20} className="text-cc-accent" />
                ) : (
                  <Copy size={20} />
                )}
              </button>
              <button
                onClick={() => onReadAloud(message.content)}
                title="Read response aloud"
                aria-label="Read response aloud"
                className="p-2 rounded hover:bg-cc-surface-hover text-cc-text-secondary transition-colors"
              >
                <Volume2 size={20} />
              </button>
              {isLast && (
                <button
                  onClick={onRegenerate}
                  title="Regenerate response"
                  aria-label="Regenerate response"
                  className="p-2.5 rounded hover:bg-cc-surface-hover text-cc-text-secondary transition-colors"
                >
                  <RefreshCw size={20} />
                </button>
              )}
              <button
                onClick={() => setActionsOpen(!actionsOpen)}
                title="More actions"
                aria-label="More actions"
                aria-expanded={actionsOpen}
                className="p-2 rounded hover:bg-cc-surface-hover text-cc-text-secondary transition-colors"
              >
                <MoreHorizontal size={20} />
              </button>
            </>
          )}
        </div>

        {actionsOpen && (
          <div className={dropdownClassName}>
            {isAssistant && (
              <>
                <button
                  onClick={() => {
                    onFeedback(message.id, "like");
                    setActionsOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-text hover:bg-cc-surface-hover"
                >
                  <ThumbsUp size={20} /> Like
                </button>
                <button
                  onClick={() => {
                    onFeedback(message.id, "dislike");
                    setActionsOpen(false);
                  }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-text hover:bg-cc-surface-hover"
                >
                  <ThumbsDown size={20} /> Dislike
                </button>
                <hr className="my-1 border-cc-border" />
              </>
            )}
            {isAssistant && message.tool_calls?.length ? (
              <button
                onClick={() => {
                  setActionsOpen(false);
                  setToolResultsOpen(!toolResultsOpen);
                }}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-text hover:bg-cc-surface-hover"
              >
                <CheckCircle2 size={20} className="mr-1" /> View tool results
              </button>
) : null}
            {!isUser && (
              <button
                onClick={() => {
                  onEdit(message);
                  setActionsOpen(false);
                }}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-text hover:bg-cc-surface-hover"
              >
                <Edit size={20} /> Edit &amp; resend
              </button>
            )}
            {!isUser && (
              <button
                onClick={() => {
                  onRetry(message);
                  setActionsOpen(false);
                }}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-text hover:bg-cc-surface-hover"
              >
                <RefreshCw size={20} /> Retry
              </button>
            )}
            {conversationId && (
              <button
                onClick={() => {
                  onDelete(conversationId);
                  setActionsOpen(false);
                }}
                className="w-full flex items-center gap-2 px-3 py-2 text-sm text-cc-danger hover:bg-cc-danger/10"
              >
                <Trash2 size={20} /> Delete conversation
              </button>
            )}
          </div>
        )}
        {toolResultsOpen && message.tool_calls?.length && (
          <div className="mt-2 rounded-xl border-cc-border bg-cc-surface p-3 text-cc-text">
            <div className="flex items-center justify-between gap-2 mb-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-cc-text-secondary uppercase tracking-wider">
                <Code size={14} /> Tool results
              </div>
              <button
                onClick={() => setToolResultsOpen(false)}
                className="p-1 rounded hover:bg-cc-surface-hover"
                title="Close tool results"
              >
                <X size={16} />
              </button>
            </div>
            {message.tool_calls.map((call, idx) => (
              <div key={idx} className="mb-3 rounded border-cc-border bg-cc-surface-hover p-2 text-sm">
                <div className="flex justify-between mb-1">
                  <span className="font-medium text-cc-text-secondary">
                    {call.tool_name ?? "Tool"}
                  </span>
                  <span
                    className={`text-xs font-medium ${
                      call.error ? "text-cc-danger" : "text-cc-accent"
                    }`}
                  >
                    {call.error ? "Error" : call.status ?? "completed"}
                  </span>
                </div>
                {call.arguments != null && Object.keys(call.arguments).length > 0 && (
                  <div className="mb-1">
                    <div className="text-[10px] text-cc-text-secondary mb-0.5">
                      Input
                    </div>
                    <pre className="text-xs overflow-x-auto border border-cc-border bg-cc-surface p-1 rounded truncate">
                      {JSON.stringify(call.arguments, null, 2)}
                    </pre>
                  </div>
                )}
                {call.error && (
                  <div className="mb-1">
                    <div className="text-[10px] text-cc-danger mb-0.5">
                      Error
                    </div>
                    <pre className="text-xs text-cc-danger break-all">
                      {String(call.error)}
                    </pre>
                  </div>
                )}
                {!call.error && call.result && (
                  <div className="mb-1">
                    <div className="text-[10px] text-cc-text-secondary mb-0.5">
                      Output
                    </div>
                    <pre className="text-xs overflow-x-auto border border-cc-border bg-cc-surface p-1 rounded truncate">
                      {JSON.stringify(call.result, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
