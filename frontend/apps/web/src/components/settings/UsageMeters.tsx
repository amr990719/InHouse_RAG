"use client";

import type { PlanOut } from "@inhouse/api-client";
import { Meter, limitLabel } from "./bits";

export function UsageMeters({ plan }: { plan: PlanOut }) {
  const keys = Object.keys(plan.limits).filter((k) => typeof plan.limits[k] !== "boolean");
  if (keys.length === 0)
    return <p className="text-sm text-on-surface-variant">No limits on this subscription.</p>;
  return (
    <div className="space-y-4">
      {keys.map((k) => (
        <Meter
          key={k}
          label={limitLabel(k)}
          used={plan.used[k] ?? 0}
          max={plan.limits[k] as number | null}
        />
      ))}
    </div>
  );
}
