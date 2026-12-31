/** The parts of a rendered Markdown tree (hast) this file touches. */
interface Node {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: Node[];
}

const CITATION = /\[(\d+(?:\s*,\s*\d+)*)\]/g;

function split(text: string): Node[] {
  const out: Node[] = [];
  let end = 0;
  for (const m of text.matchAll(CITATION)) {
    if (m.index > end) out.push({ type: "text", value: text.slice(end, m.index) });
    for (const n of (m[1] ?? "").split(","))
      out.push({ type: "element", tagName: "cite", properties: { n: n.trim() }, children: [] });
    end = m.index + m[0].length;
  }
  if (end < text.length) out.push({ type: "text", value: text.slice(end) });
  return out;
}

/** Rehype plugin: [1] and [1, 2] become <cite n="1"> elements (not inside code), and a <br>,
 *  which models write for a line break in a table cell, becomes a real one. Other HTML stays text. */
export function splitCitations() {
  return function walk(node: Node): void {
    if (!node.children || node.tagName === "code") return;
    node.children = node.children.flatMap((c) => {
      if (c.type === "text") return split(c.value ?? "");
      if (c.type === "raw" && /^<br\s*\/?>$/i.test(c.value ?? ""))
        return [{ type: "element", tagName: "br", properties: {}, children: [] }];
      walk(c);
      return [c];
    });
  };
}

const INLINE_MATH = /(?<![\\$\w])\$(?!\$)([^$\n]+)\$(?![\w$])/g;
/** A LaTeX sign, a short name (n, sd) or a simple sum (n-1). */
const LOOKS_LIKE_MATH =
  /[\\^_=<>]|^\p{L}{1,3}$|^(?=.*\p{L})[\p{L}\d]{1,3}\s*[-+*/]\s*[\p{L}\d]{1,3}$/u;

/** Models write formulas as $x$, \(x\), \[x\] or $$x$$; the parser is set to read only $$x$$. A pair of
 *  single dollars counts as a formula only when it looks like one, so "$50 and $30" stays money. */
export function markMath(text: string): string {
  return text
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, m: string) => "\n$$\n" + m.trim() + "\n$$\n")
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, m: string) => "$$" + m.trim() + "$$")
    .replace(INLINE_MATH, (all, m: string) =>
      LOOKS_LIKE_MATH.test(m.trim()) ? "$$" + m.trim() + "$$" : all,
    );
}
