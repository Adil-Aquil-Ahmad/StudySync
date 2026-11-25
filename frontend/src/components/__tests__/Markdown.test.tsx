import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Markdown from "../Markdown";

/** What the reader actually sees. KaTeX also embeds the original LaTeX in a hidden
 *  MathML annotation for screen readers and copy-paste, so textContent is not a fair
 *  test of what rendered. */
function visibleMath(container: HTMLElement): string {
  return Array.from(container.querySelectorAll(".katex-html"))
    .map((n) => n.textContent ?? "")
    .join(" ");
}

describe("Markdown", () => {
  it("renders inline LaTeX instead of printing dollar signs", () => {
    const { container } = render(<Markdown>{"Draw a grid ($6 \\times 6 = 36$)."}</Markdown>);
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(visibleMath(container)).toContain("6×6=36");
    expect(container.querySelector("p")?.textContent).not.toMatch(/\$6/);
  });

  it("renders the bold-number case that showed as \\mathbf{61}", () => {
    const { container } = render(<Markdown>{"Next number: $\\mathbf{61}$."}</Markdown>);
    expect(visibleMath(container)).toContain("61");
    expect(visibleMath(container)).not.toContain("mathbf");
  });

  it("renders \\dots and \\implies as symbols", () => {
    const { container } = render(<Markdown>{"$+6, +12, \\dots \\implies 37 + 24 = 61$"}</Markdown>);
    const visible = visibleMath(container);
    expect(visible).not.toContain("dots");
    expect(visible).not.toContain("implies");
    expect(visible).toContain("37+24=61");
  });

  it("renders a fraction", () => {
    const { container } = render(<Markdown>{"The sum is $\\frac{n(n+1)}{2}$."}</Markdown>);
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(visibleMath(container)).not.toContain("frac");
  });

  it("renders display maths as its own block when $$ is on its own line", () => {
    const { container } = render(<Markdown>{"Formula:\n\n$$\n\\frac{n(n+1)}{2}\n$$\n"}</Markdown>);
    expect(container.querySelector(".katex-display")).not.toBeNull();
  });

  it("renders GFM tables", () => {
    render(<Markdown>{"| a | b |\n| - | - |\n| 1 | 2 |"}</Markdown>);
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("shows a broken formula as text instead of blanking the answer", () => {
    const { container } = render(<Markdown>{"Start $\\frac{1}{$ end of the answer"}</Markdown>);
    expect(container.textContent).toContain("end of the answer");
  });

  it("leaves ordinary prose alone", () => {
    render(<Markdown>{"**Rule:** Multiply a counting number by itself."}</Markdown>);
    expect(screen.getByText("Rule:")).toBeInTheDocument();
  });
});
