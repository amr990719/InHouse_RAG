import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ChatSource } from "@inhouse/api-client";
import { AnswerText } from "./AnswerText";
import { markMath } from "./answerMarkdown";

const source = (index: number) =>
  ({ index, document_id: "d", filename: "a.pdf", page: 1, snippet: "" }) as ChatSource;

const render = (text: string, cited: number[] = []) =>
  renderToStaticMarkup(
    createElement(AnswerText, {
      text,
      sources: cited.map(source),
      openIndex: null,
      onOpen: () => undefined,
    }),
  );

describe("AnswerText", () => {
  it("renders a table with its citations as buttons", () => {
    const html = render(
      "| Test | Groups |\n|---|---|\n| **t-test** | two [1]<br>or one [2, 3] |",
      [1, 3],
    );
    expect(html).toContain("<table");
    expect(html).toMatch(/<th [^>]*>Test<\/th>/);
    expect(html).toContain("<strong>t-test</strong>");
    expect(html).toContain('aria-label="Show source 1"');
    expect(html).toContain('aria-label="Show source 3"');
    expect(html).toContain("[2]"); // no such source: stays text
    expect(html).toMatch(/<br\/?>/);
  });

  it("keeps line breaks and plain text as they are", () => {
    expect(render("one\ntwo")).toContain("one\ntwo");
  });

  it("never loads or links to an outside address", () => {
    const html = render(
      '![x](https://evil.test/a.png) [click](https://evil.test) https://evil.test/b <img src="https://evil.test/c"> $$\\href{https://evil.test/d}{x}\\includegraphics{https://evil.test/e}$$',
    );
    expect(html).toContain("click");
    expect(html).not.toMatch(/<(img|a|script|iframe)\b/);
    expect(html).not.toMatch(/<[^>]*\s(src|href)=/);
  });

  it("renders formulas", () => {
    expect(render("The mean $$\\bar{x} = \\frac{1}{n}$$ is")).toContain('class="katex"');
    expect(render("\\[ a = b \\]")).toContain("katex-display");
    expect(render("power is $1 - \\beta$ [1]", [1])).toContain('class="katex"');
  });
});

describe("markMath", () => {
  it("tells formulas from money", () => {
    expect(markMath("$1 - \\beta$ and $n$ and \\(x_i\\)")).toBe(
      "$$1 - \\beta$$ and $$n$$ and $$x_i$$",
    );
    expect(markMath("by $ n-1 $, so $sd$")).toBe("by $$n-1$$, so $$sd$$");
    for (const money of ["It costs $50 [1] and $30.", "$5-$10 or $20", "a $50 fee, $ 30 a month"])
      expect(markMath(money)).toBe(money);
    expect(markMath("$$x = 1$$")).toBe("$$x = 1$$");
  });
});
