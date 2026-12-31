"use client";

import { createContext, memo, useContext, useMemo } from "react";
import Markdown, { type Components } from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import type { ChatSource } from "@inhouse/api-client";
import { markMath, splitCitations } from "./answerMarkdown";
import "katex/dist/katex.min.css";

/** A small numbered square: solid when its source is open in the panel, tinted otherwise. */
export function SourceBadge({ n, active }: { n: number; active: boolean }) {
  return (
    <span
      className={`inline-flex size-5 shrink-0 items-center justify-center rounded-md text-xs leading-none font-semibold ${
        active ? "bg-primary text-on-primary" : "bg-primary-fixed/45 text-primary"
      }`}
    >
      {n}
    </span>
  );
}

type Citations = { known: Set<number>; openIndex: number | null; onOpen: (index: number) => void };
const CitationContext = createContext<Citations>({
  known: new Set(),
  openIndex: null,
  onOpen: () => undefined,
});

/** One [n]: a button that opens the source, or plain text when there is no such source. */
function Citation({ n }: { n: number }) {
  const { known, openIndex, onOpen } = useContext(CitationContext);
  if (!known.has(n)) return <>[{n}]</>;
  return (
    <button
      type="button"
      aria-label={`Show source ${n}`}
      onClick={() => onOpen(n)}
      className="mx-0.5 inline-flex align-[0.1em] transition-transform hover:-translate-y-px"
    >
      <SourceBadge n={n} active={openIndex === n} />
    </button>
  );
}

/* Answers can repeat text from an uploaded document, so nothing in them may load or link to an
   outside address: no images, and of a link only its text. HTML tags are shown as text (never add
   rehype-raw), and KaTeX keeps its default `trust: false`. */
const DISALLOWED = ["a", "img"];

const heading: Components["h1"] = ({ children }) => (
  <p className="text-lg leading-snug font-semibold">{children}</p>
);

const COMPONENTS: Components = {
  cite: ({ node }) => <Citation n={Number(node?.properties.n)} />,
  p: ({ children }) => <p className="whitespace-pre-line">{children}</p>,
  h1: heading,
  h2: heading,
  h3: heading,
  h4: heading,
  h5: heading,
  h6: heading,
  ul: ({ children }) => <ul className="list-disc space-y-1 pl-6">{children}</ul>,
  ol: ({ children, start }) => (
    <ol start={start} className="list-decimal space-y-1 pl-6">
      {children}
    </ol>
  ),
  blockquote: ({ children }) => (
    <blockquote className="border-l-2 border-outline-variant pl-4 text-on-surface-variant">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="border-outline-variant" />,
  code: ({ children }) => (
    <code className="rounded bg-surface-container px-1 py-0.5 font-mono text-[0.9em]">
      {children}
    </code>
  ),
  pre: ({ children }) => (
    <pre className="overflow-x-auto rounded-xl bg-surface-container p-3 text-sm">{children}</pre>
  ),
  table: ({ children }) => (
    // Focusable, so a wide table can also be scrolled with the keyboard.
    <div
      role="region"
      aria-label="Table"
      tabIndex={0}
      className="overflow-x-auto rounded-xl border border-outline-variant"
    >
      <table className="w-full border-collapse text-[15px] leading-normal">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-surface-container-low">{children}</thead>,
  tr: ({ children }) => (
    <tr className="border-b border-outline-variant last:border-b-0 [thead_&]:border-b">
      {children}
    </tr>
  ),
  th: ({ children, style }) => (
    <th scope="col" style={style} className="min-w-28 px-3.5 py-2.5 text-start font-semibold">
      {children}
    </th>
  ),
  td: ({ children, style }) => (
    <td style={style} className="min-w-28 px-3.5 py-2.5 align-top">
      {children}
    </td>
  ),
};

/** Parsed again only when the text changes, not when a source opens or another answer streams. */
const Body = memo(function Body({ text }: { text: string }) {
  return (
    <Markdown
      remarkPlugins={[
        [remarkGfm, { singleTilde: false }],
        [remarkMath, { singleDollarTextMath: false }],
      ]}
      rehypePlugins={[splitCitations, rehypeKatex]}
      disallowedElements={DISALLOWED}
      unwrapDisallowed
      components={COMPONENTS}
    >
      {markMath(text)}
    </Markdown>
  );
});

/** An answer: Markdown (tables, lists, bold, formulas) with its [n] citations as buttons. */
export function AnswerText({
  text,
  sources,
  openIndex,
  onOpen,
}: {
  text: string;
  sources: ChatSource[];
  openIndex: number | null;
  onOpen: (index: number) => void;
}) {
  const known = useMemo(() => new Set(sources.map((s) => s.index)), [sources]);
  return (
    <CitationContext value={{ known, openIndex, onOpen }}>
      <div
        dir="auto"
        className="flex min-w-0 flex-col gap-4 text-base leading-[1.65] [&_.katex]:[direction:ltr] [&_.katex]:[unicode-bidi:isolate] [&_.katex-display]:my-2 [&_.katex-display]:overflow-x-auto [&_.katex-display]:overflow-y-hidden"
      >
        <Body text={text} />
      </div>
    </CitationContext>
  );
}
