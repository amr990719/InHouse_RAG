"use client";

import { useWorkspace } from "@inhouse/api-client";
import { Section, StatusChip } from "@/components/settings/bits";

export default function WorkspacePage() {
  const { org } = useWorkspace();
  if (!org) return null;
  const rows: [string, React.ReactNode][] = [
    ["Name", org.name],
    ["Your role", org.role],
    ["Plan", org.plan_id],
    ["Subscription", <StatusChip key="s" status={org.subscription_status} />],
  ];
  return (
    <Section title="Workspace">
      <dl className="grid grid-cols-[max-content_1fr] gap-x-8 gap-y-2 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-on-surface-variant">{k}</dt>
            <dd className="font-semibold">{v}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-on-surface-variant">Contact us to change the workspace name.</p>
    </Section>
  );
}
