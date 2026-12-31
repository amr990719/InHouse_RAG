"use client";

import { useState } from "react";
import { useGetIndexReportQuery, type DocumentOut } from "@inhouse/api-client";
import { Skeleton } from "../settings/bits";
import { Chip, Icon, Notice } from "../ui";

type Split = NonNullable<DocumentOut["split"]>;

const STATUS: Record<Split["status"], { label: string; tone: "neutral" | "primary" | "success" }> =
  {
    improved: { label: "Improved by testing", tone: "success" },
    kept: { label: "Tested", tone: "primary" },
    rule: { label: "Not tested", tone: "neutral" },
  };

/** One line under a document: how the chunking agent split it, with the full report on demand. */
export function SplitReport({ doc }: { doc: DocumentOut }) {
  const [open, setOpen] = useState(false);
  const split = doc.split;
  if (!split) return null;
  const status = STATUS[split.status];
  return (
    <div className="border-t border-outline-variant">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full flex-wrap items-center gap-2 px-4 py-2.5 text-left text-sm hover:bg-surface"
      >
        <Icon name="content_cut" className="!text-lg text-outline" />
        <span className="min-w-0 flex-1">
          {split.label} · {split.pieces} {split.pieces === 1 ? "piece" : "pieces"}
        </span>
        {split.testing ? (
          <Chip tone="primary" icon="science">
            {split.step ?? "Waiting to be tested"}
          </Chip>
        ) : (
          <Chip tone={status.tone}>{status.label}</Chip>
        )}
        <Icon name={open ? "expand_less" : "expand_more"} />
      </button>
      {open && <Details documentId={doc.id} testing={split.testing} />}
    </div>
  );
}

function Details({ documentId, testing }: { documentId: string; testing: boolean }) {
  const { data: r, isError } = useGetIndexReportQuery(
    { documentId },
    { pollingInterval: testing ? 3000 : 0, refetchOnMountOrArgChange: true },
  );
  if (isError) return <Notice tone="error">Could not load the report.</Notice>;
  if (!r) return <Skeleton className="m-4 h-24" />;
  const { found, answers } = r;
  return (
    <div className="space-y-5 px-4 pt-1 pb-5 text-sm">
      <p className="max-w-2xl">{r.reason}</p>
      {r.note && <p className="max-w-2xl text-on-surface-variant">{r.note}</p>}

      {found && (
        <div>
          <h4 className="mb-2 font-bold text-primary">
            Compared with the old fixed split (600 characters)
          </h4>
          <table className="w-full max-w-2xl border border-outline-variant text-left">
            <thead className="bg-surface text-on-surface-variant">
              <tr>
                <th className="px-3 py-1.5 font-semibold">Measured on new questions</th>
                <th className="px-3 py-1.5 font-semibold">Before</th>
                <th className="px-3 py-1.5 font-semibold">Now</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              <Row name="Search found the answer" of={found.of} a={found.before} b={found.now} />
              {answers?.before &&
                answers.now &&
                (["correct", "complete", "grounded"] as const).map((k) => (
                  <Row
                    key={k}
                    name={
                      {
                        correct: "Answer is correct",
                        complete: "Answer is complete",
                        grounded: "Answer uses only the document",
                      }[k]
                    }
                    of={answers.now.questions}
                    ofBefore={answers.before.questions}
                    a={answers.before[k]}
                    b={answers.now[k]}
                  />
                ))}
            </tbody>
          </table>
          <p className="mt-1.5 max-w-2xl text-xs text-on-surface-variant">
            The questions were written by a model and were not used to choose the split. With so few
            of them, a difference of one or two can be chance.
          </p>
        </div>
      )}

      {r.trials.length > 0 && (
        <div>
          <h4 className="mb-2 font-bold text-primary">What the agent tried</h4>
          <ol className="max-w-2xl divide-y divide-outline-variant border border-outline-variant">
            {r.trials.map((t, i) => (
              <li key={i} className="flex gap-3 px-3 py-2">
                <Icon
                  name={t.chosen ? "check_circle" : "radio_button_unchecked"}
                  className={`mt-0.5 !text-lg ${t.chosen ? "text-success" : "text-outline"}`}
                />
                <div className="min-w-0 flex-1">
                  <p className={t.chosen ? "font-bold" : ""}>
                    {t.label} · {t.pieces} pieces
                  </p>
                  <p className="text-on-surface-variant">{t.why}</p>
                </div>
                <span className="shrink-0 text-right">
                  {t.found} of {t.found + t.cut + t.buried} found
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {r.examples.length > 0 && (
        <details className="max-w-2xl">
          <summary className="cursor-pointer font-bold text-primary">Test questions</summary>
          <ul className="mt-2 divide-y divide-outline-variant border border-outline-variant">
            {r.examples.map((e, i) => (
              <li key={i} className="flex gap-3 px-3 py-2">
                <Icon
                  name={e.now ? "check" : "close"}
                  className={`mt-0.5 !text-lg ${e.now ? "text-success" : "text-error"}`}
                />
                <div className="min-w-0" dir="auto">
                  <p>{e.question}</p>
                  <p className="text-on-surface-variant">{e.answer}</p>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}

      <p className="text-xs text-on-surface-variant">
        {(r.text_kept * 100).toFixed(1)}% of the text kept, {r.rows_cut} table rows cut in two
        {r.model && r.seconds !== null ? `. Tested with ${r.model} in ${r.seconds} s` : ""}.
      </p>
    </div>
  );
}

function Row({
  name,
  a,
  b,
  of,
  ofBefore = of,
}: {
  name: string;
  a: number;
  b: number;
  of: number;
  ofBefore?: number;
}) {
  return (
    <tr>
      <td className="px-3 py-1.5">{name}</td>
      <td className="px-3 py-1.5">
        {a} of {ofBefore}
      </td>
      <td className="px-3 py-1.5 font-bold">
        {b} of {of}
      </td>
    </tr>
  );
}
