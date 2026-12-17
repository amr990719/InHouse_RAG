"use client";

import { useState } from "react";
import {
  errorMessage,
  useGetSettingsQuery,
  useListAgentsQuery,
  usePutDefaultAgentMutation,
  usePutEgressPolicyMutation,
  useWorkspace,
} from "@inhouse/api-client";
import { AgentsList } from "@/components/agents/AgentsList";
import { Notice, SelectField } from "@/components/ui";
import { Section, SectionSkeleton } from "@/components/settings/bits";

const POLICIES = [
  { value: "platform_only", label: "Platform models only" },
  { value: "any", label: "Any model, including external providers" },
];

export default function ModelsPage() {
  const { org } = useWorkspace();
  const orgId = org?.id ?? "";
  const settings = useGetSettingsQuery({ orgId }, { skip: !org });
  const agents = useListAgentsQuery();
  const [putAgent] = usePutDefaultAgentMutation();
  const [putPolicy] = usePutEgressPolicyMutation();
  const [error, setError] = useState<string | null>(null);

  async function save(run: () => Promise<{ error?: unknown }>) {
    setError(null);
    const r = await run();
    if (r.error) setError(errorMessage(r.error));
  }

  if (settings.isLoading) return <SectionSkeleton />;
  if (settings.error) return <Notice tone="error">{errorMessage(settings.error)}</Notice>;
  const s = settings.data;

  return (
    <div className="space-y-6">
      {error && <Notice tone="error">{error}</Notice>}
      {s && (
        <Section title="Company defaults">
          <div className="grid gap-4 sm:grid-cols-2">
            <SelectField
              id="default-agent"
              label="Default model"
              value={s.default_agent_id ?? ""}
              onChange={(e) =>
                void save(() =>
                  putAgent({ orgId, defaultAgentIn: { agent_id: e.target.value || null } }),
                )
              }
              options={[
                { value: "", label: "Platform default" },
                ...(agents.data ?? []).map((a) => ({
                  value: a.id,
                  label: `${a.provider} · ${a.model}`,
                })),
              ]}
            />
            <SelectField
              id="egress"
              label="Where prompts may go"
              value={s.egress_policy}
              onChange={(e) =>
                void save(() =>
                  putPolicy({
                    orgId,
                    egressPolicyIn: { policy: e.target.value as "platform_only" | "any" },
                  }),
                )
              }
              options={POLICIES}
            />
          </div>
          <p className="text-sm text-on-surface-variant">
            <b>Platform models only</b>: document excerpts and questions are only sent to models we
            run. Nothing goes to outside providers. <b>Any model</b> also allows members to use
            external providers such as Claude or ChatGPT with their own keys; excerpts are then sent
            to that provider.
          </p>
        </Section>
      )}
      <Section title="Agents">
        <AgentsList />
      </Section>
    </div>
  );
}
