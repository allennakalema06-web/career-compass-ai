import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

type HighlightPlugin = typeof import("rehype-highlight")["default"];

interface MarkdownRendererProps {
  children?: string;
  className?: string;
  streaming?: boolean;
}

export function MarkdownRenderer({
  children,
  className,
  streaming = false,
}: MarkdownRendererProps) {
  const [highlightPlugin, setHighlightPlugin] = useState<HighlightPlugin | null>(null);
  const containsCodeBlock = Boolean(children?.includes("```"));

  useEffect(() => {
    if (!containsCodeBlock || highlightPlugin) return;
    let active = true;
    void import("rehype-highlight").then(({ default: plugin }) => {
      if (active) setHighlightPlugin(() => plugin);
    });
    return () => {
      active = false;
    };
  }, [containsCodeBlock, highlightPlugin]);

  if (!children) return null;

  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={highlightPlugin ? [highlightPlugin] : []}
        components={{
          code({ inline, className, children }: any) {
            const match = /language-(\w+)/.exec(className || "");
            return !inline && match ? (
              <div
                className="relative my-4 overflow-hidden rounded-xl border-cc-border"
              >
                <pre className="relative p-4 overflow-x-auto font-mono text-sm">
                  <code className={`language-${match[1]}`}>{children}</code>
                </pre>
              </div>
            ) : (
              <code className={inline ? "" : "font-mono text-sm"}>{children}</code>
            );
          },
        }}
      >
        {children}
      </ReactMarkdown>
      {streaming && (
        <span className="animate-pulse font-mono">▋</span>
      )}
    </div>
  );
}
