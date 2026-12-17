"use client";

import { useEffect, useState, type ReactNode } from "react";
import { errorMessage, useGetPricingQuery, useGetQuoteQuery } from "@inhouse/api-client";
import { Notice } from "../ui";
import { SectionSkeleton, formatMoney, limitLabel } from "../settings/bits";

export interface Quantities {
  seats: number;
  docPacks: number;
}

const clamp = (n: number, lo: number, hi: number) =>
  Math.min(hi, Math.max(lo, Number.isFinite(n) ? Math.round(n) : lo));

const unit = (key: string, n: number) =>
  key === "storage_mb" ? `${n.toLocaleString()} MB` : n.toLocaleString();

function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/**
 * Users and document packs with a live monthly price from GET /quote. All numbers come from the API.
 * Renders hidden inputs `seats` and `doc_packs` so a surrounding native form can read them.
 */
export function PriceCalculator({
  initial,
  used,
  action,
}: {
  initial?: Partial<Quantities>;
  /** Current usage by limit key, shown as "x of N" next to each limit. */
  used?: Record<string, number>;
  /** Rendered under the total, gets the chosen quantities. */
  action?: (q: Quantities) => ReactNode;
}) {
  const pricing = useGetPricingQuery();
  const p = pricing.data;
  const [seats, setSeats] = useState(initial?.seats ?? 0);
  const [packs, setPacks] = useState(initial?.docPacks ?? 0);
  const [seeded, setSeeded] = useState(false);
  if (p && !seeded) {
    setSeeded(true);
    setSeats(clamp(initial?.seats ?? p.min_seats, p.min_seats, p.max_seats));
    setPacks(clamp(initial?.docPacks ?? p.min_doc_packs, p.min_doc_packs, p.max_doc_packs));
  }
  const q = useDebounced({ seats, docPacks: packs });
  const quote = useGetQuoteQuery(q, { skip: !p || !seeded });

  if (pricing.isLoading) return <SectionSkeleton />;
  if (!p) return <Notice tone="error">{errorMessage(pricing.error)}</Notice>;

  const fresh = quote.data && quote.data.seats === seats && quote.data.doc_packs === packs;
  const money = (c: number) => formatMoney(c, p.currency);
  const field = "w-24 border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm";
  const features = Object.entries(p.features).filter(([, on]) => on);

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="space-y-6 border border-outline-variant bg-surface p-6">
        <input type="hidden" name="seats" value={seats} />
        <input type="hidden" name="doc_packs" value={packs} />
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-3">
            <label htmlFor="calc-seats" className="text-sm font-bold">
              Users
            </label>
            <input
              id="calc-seats"
              type="number"
              min={p.min_seats}
              max={p.max_seats}
              value={seats}
              onChange={(e) => setSeats(clamp(e.target.valueAsNumber, p.min_seats, p.max_seats))}
              className={field}
            />
          </div>
          <input
            type="range"
            aria-label="Users"
            min={p.min_seats}
            max={p.max_seats}
            value={seats}
            onChange={(e) => setSeats(Number(e.target.value))}
            className="w-full accent-primary"
          />
          <p className="text-xs text-on-surface-variant">
            {money(p.price_per_seat_cents)} per user / month
          </p>
        </div>
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-3">
            <label htmlFor="calc-packs" className="text-sm font-bold">
              Document packs
            </label>
            <input
              id="calc-packs"
              type="number"
              min={p.min_doc_packs}
              max={p.max_doc_packs}
              value={packs}
              onChange={(e) =>
                setPacks(clamp(e.target.valueAsNumber, p.min_doc_packs, p.max_doc_packs))
              }
              className={field}
            />
          </div>
          <input
            type="range"
            aria-label="Document packs"
            min={p.min_doc_packs}
            max={p.max_doc_packs}
            value={packs}
            onChange={(e) => setPacks(Number(e.target.value))}
            className="w-full accent-primary"
          />
          <p className="text-sm">
            {packs} {packs === 1 ? "pack" : "packs"} ={" "}
            <b>{(packs * p.doc_pack_size).toLocaleString()}</b> documents
          </p>
          <p className="text-xs text-on-surface-variant">
            {money(p.price_per_doc_pack_cents)} per pack of {p.doc_pack_size.toLocaleString()}{" "}
            documents / month
          </p>
        </div>
      </div>

      <div className="space-y-4 border border-outline-variant bg-surface p-6">
        <div aria-live="polite">
          <p className="text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
            Estimated monthly price
          </p>
          <p className={`text-3xl font-bold ${fresh ? "" : "opacity-50"}`}>
            {quote.data ? money(quote.data.monthly_total_cents) : "..."}
            <span className="text-sm font-normal text-on-surface-variant"> / month</span>
          </p>
          {quote.data && (
            <p className="text-sm text-on-surface-variant">
              {quote.data.seats} users {money(quote.data.seats_total_cents)} +{" "}
              {quote.data.doc_packs} document {quote.data.doc_packs === 1 ? "pack" : "packs"}{" "}
              {money(quote.data.doc_packs_total_cents)}
            </p>
          )}
          {quote.isError && <Notice tone="error">{errorMessage(quote.error)}</Notice>}
        </div>
        {quote.data && (
          <ul className="space-y-1 text-sm">
            {Object.entries(quote.data.limits).map(([k, v]) => (
              <li key={k} className="flex justify-between gap-3">
                <span>{limitLabel(k)}</span>
                <span className="text-on-surface-variant">
                  {used && k in used ? `${unit(k, used[k] ?? 0)} of ` : ""}
                  {unit(k, v)}
                  {k === "credits" ? " / month" : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
        {features.length > 0 && (
          <p className="text-sm text-on-surface-variant">
            All features included: {features.map(([k]) => limitLabel(k).toLowerCase()).join(", ")}.
          </p>
        )}
        {action?.({ seats, docPacks: packs })}
      </div>
    </div>
  );
}
