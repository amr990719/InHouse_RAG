"use client";

import { errorMessage, useGetPlanQuery, useWorkspace } from "@inhouse/api-client";
import { Notice } from "@/components/ui";
import { Section, SectionSkeleton } from "@/components/settings/bits";
import { UsageMeters } from "@/components/settings/UsageMeters";

export default function UsagePage() {
  const { org } = useWorkspace();
  const {
    data: plan,
    isLoading,
    error,
  } = useGetPlanQuery({ orgId: org?.id ?? "" }, { skip: !org });
  if (error) return <Notice tone="error">{errorMessage(error)}</Notice>;
  if (isLoading || !plan) return <SectionSkeleton />;
  return (
    <Section title={`Usage on the ${plan.name} plan`}>
      <p className="text-sm text-on-surface-variant">
        Counts are live. Monthly credits reset each billing period.
      </p>
      <UsageMeters plan={plan} />
    </Section>
  );
}
