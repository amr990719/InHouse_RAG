"use client";

import { MemberPanel } from "@/components/team/MemberPanel";
import Link from "next/link";
import { useGetPlanQuery, useWorkspace } from "@inhouse/api-client";
import { Section } from "@/components/settings/bits";

export default function MembersPage() {
  const { org } = useWorkspace();
  const plan = useGetPlanQuery({ orgId: org?.id ?? "" }, { skip: !org });
  if (!org) return null;
  const seats = plan.data?.seats;
  return (
    <Section title="Members">
      {seats != null && (
        <p className="mb-3 text-sm text-on-surface-variant">
          {plan.data?.used.members ?? 0} of {seats} users used.{" "}
          <Link href="/settings/billing" className="font-semibold text-primary underline">
            Add more users
          </Link>
        </p>
      )}
      <MemberPanel orgId={org.id} />
    </Section>
  );
}
