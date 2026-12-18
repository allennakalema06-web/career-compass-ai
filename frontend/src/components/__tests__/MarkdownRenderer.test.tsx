import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";

describe("MarkdownRenderer", () => {
  it("renders markdown content", () => {
    render(<MarkdownRenderer children="# Hello World" />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Hello World"
    );
  });

  it("renders code blocks with syntax highlighting wrapper", () => {
    render(
      <MarkdownRenderer children="```python\nprint('hi')\n```" />
    );
    expect(screen.getByRole("code")).toBeInTheDocument();
  });

  it("renders tables without crashing", () => {
    const { container } = render(
      <MarkdownRenderer children="| A | B |\n|---|---|\n| 1 | 2 |" />
    );
    expect(container.textContent).toContain("A");
    expect(container.textContent).toContain("1");
    expect(container.textContent).toContain("B");
    expect(container.textContent).toContain("2");
  });

  it("renders nothing for empty content", () => {
    render(<MarkdownRenderer children="" />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });

  it("renders nothing for null content", () => {
    render(<MarkdownRenderer children={undefined} />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });
});
