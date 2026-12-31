"use client";

import { useEffect, useState } from "react";
import { useGetPlanQuery, useWorkspace } from "@inhouse/api-client";
import { useAppSelector } from "@inhouse/store";
import { Icon, Meter } from "../ui";

const label = (k: string) => {
  const w = k.replace(/_mb$/, "").replace(/_/g, " ");
  return w.charAt(0).toUpperCase() + w.slice(1);
};
const unit = (k: string) => (k.endsWith("_mb") ? " MB" : "");

/** Header chip with the most-used plan metric; a popover lists them all. */
export function UsageSummary() {
  const { org } = useWorkspace();
  const { data: plan, refetch } = useGetPlanQuery(
    { orgId: org?.id ?? "" },
    { skip: org?.role !== "admin", pollingInterval: 60_000 },
  );
  // Latest finished mutation anywhere: counts may have changed, so refresh.
  const lastMutation = useAppSelector((s) =>
    Math.max(0, ...Object.values(s.api.mutations).map((m) => m?.fulfilledTimeStamp ?? 0)),
  );
  useEffect(() => {
    if (lastMutation && org?.role === "admin") void refetch();
  }, [lastMutation]);
  const [open, setOpen] = useState(false);

  const rows = Object.entries(plan?.limits ?? {})
    .filter((e): e is [string, number] => typeof e[1] === "number")
    .map(([k, max]) => ({ key: k, max, used: plan?.used[k] ?? 0 }));
  if (!plan || rows.length === 0) return null;
  const ratio = (r: { used: number; max: number }) => (r.max ? r.used / r.max : 0);
  const top = rows.reduce((a, b) => (ratio(b) > ratio(a) ? b : a));
  const tone =
    ratio(top) >= 1 ? "text-error-container" : ratio(top) >= 0.8 ? "text-warning-container" : "";

  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-haspopup="true"
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        className={`flex items-center gap-1.5 text-sm text-on-primary/70 hover:text-on-primary ${tone}`}
      >
        <Icon name="data_usage" />
        <span className="hidden sm:inline">
          {label(top.key)} {top.used}/{top.max}
          {unit(top.key)}
        </span>
      </button>
      {open && (
        <div
          className="absolute right-0 z-50 mt-2 w-72 space-y-3 border border-outline-variant bg-surface p-4 text-on-surface shadow-card"
          onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        >
          <p className="text-xs font-semibold tracking-widest text-on-surface-variant uppercase">
            {plan.name} plan usage
          </p>
          {rows.map((r) => (
            <Meter key={r.key} label={label(r.key)} value={r.used} max={r.max} unit={unit(r.key)} />
          ))}
        </div>
      )}
    </div>
  );
}
