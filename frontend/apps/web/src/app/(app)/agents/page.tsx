"use client";

import { SettingsGate } from "@/components/settings/SettingsGate";
import { useWorkspace } from "@inhouse/api-client";
import { AgentsList } from "@/components/agents/AgentsList";
import { SearchModelsSection } from "@/components/agents/SearchModelsSection";
import { PageHeader } from "@/components/ui";

export default function AgentsPage() {
  const { org } = useWorkspace();
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Models"
        title="Agents"
        description="Choose which model answers your questions. Bring your own key or use the platform agent."
      />
      <SettingsGate>
        <AgentsList />
        {org?.role === "admin" && (
          <div className="mt-10 space-y-4">
            <div>
              <h2 className="mb-2 font-headline text-xl font-extrabold tracking-tight text-primary">
                Search models
              </h2>
              <p className="text-sm text-on-surface-variant">
                Search models turn your documents into vectors so chat can find the right passages.
                Chat models above only write the answer. Some providers (OpenAI, Google) offer both
                with one key; Claude and Grok have no search model, so chat with them still searches
                with a search model listed here. Each note group picks its own in the Library.
              </p>
            </div>
            <SearchModelsSection />
          </div>
        )}
      </SettingsGate>
    </div>
  );
}
