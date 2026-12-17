"use client";

import { useState } from "react";
import { useListAgentsQuery } from "@inhouse/api-client";
import { AddAgentForm } from "./AddAgentForm";
import { AgentRow } from "./AgentRow";
import { Button, EmptyState, Notice } from "../ui";

export function AgentsList() {
  const { data: agents, isLoading, isError } = useListAgentsQuery();
  const [adding, setAdding] = useState(false);
  const addButton = (
    <Button icon="add" onClick={() => setAdding(true)}>
      Add agent
    </Button>
  );

  return (
    <div className="space-y-6">
      {!adding && <div className="flex justify-end">{addButton}</div>}
      {adding && <AddAgentForm onDone={() => setAdding(false)} />}
      {isError && <Notice tone="error">Could not load your agents.</Notice>}
      {isLoading && <p className="text-on-surface-variant">Loading…</p>}
      {agents && agents.length === 0 && (
        <EmptyState
          icon="smart_toy"
          title="No agents yet"
          text="Chat uses the built-in local model until you add your own Claude, ChatGPT, Gemini or Grok key."
          action={!adding && addButton}
        />
      )}
      <div className="space-y-3">
        {agents?.map((a) => (
          <AgentRow key={a.id} agent={a} />
        ))}
      </div>
    </div>
  );
}
