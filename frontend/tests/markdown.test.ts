import { describe, it, expect } from "vitest";
import { renderMarkdown } from "../src/lib/markdown";
describe("grounded markdown", () => {
  it("renders tables, bold and only valid citation links", () => {
    const html = renderMarkdown(
      "**UniSpine-GS** [1] [2024]\n\n|方法|结果|\n|---|---|\n|A|B|",
      1,
    );
    expect(html).toContain("<strong>UniSpine-GS</strong>");
    expect(html).toContain("<table>");
    expect(html).toContain('data-citation="1"');
    expect(html).not.toContain('data-citation="2024"');
  });
  it("rejects executable HTML, remote images and javascript links", () => {
    const html = renderMarkdown(
      "<script>alert(1)</script> ![image](https://evil.example/a.png) [click](javascript:alert(1))",
    );
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img");
    expect(html).not.toContain('href="javascript:');
  });
  it("renders mathematical notation", () => {
    expect(renderMarkdown("能量 $E=mc^2$")).toContain("katex");
  });
});

it("keeps math inside code literal and handles unfinished streaming markdown", () => {
  expect(renderMarkdown("```text\n$E=mc^2$\n```")).not.toContain(
    'class="katex"',
  );
  expect(() => renderMarkdown("**尚未结束的")).not.toThrow();
  expect(renderMarkdown("$$E=mc^2$$")).toContain("katex-display");
});

import { renderEvidence } from "../src/lib/markdown";
it("renders only explicit evidence formulas and keeps untrusted PDF text inert", () => {
  const html = renderEvidence(
    "Literal <script>alert(1)</script> **PDF**\n\nFormula $E=mc^2$ and \\(x_i\\).",
  );
  expect(html).not.toContain("<script>");
  expect(html).not.toContain("<strong>PDF</strong>");
  expect(html).toContain("**PDF**");
  expect(html.match(/class="katex"/g)).toHaveLength(2);
  expect(renderEvidence("$$\\sum_{i=1}^n x_i$$")).toContain("katex-display");
  expect(renderEvidence(" = x")).toContain(" = x");
});
