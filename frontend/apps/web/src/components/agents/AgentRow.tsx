"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  usePutEgressPolicyMutation,
  useWorkspace,
  useDeleteAgentMutation,
  useTestAgentMutation,
  useUpdateAgentMutation,
  type AgentOut,
} from "@inhouse/api-client";
import { Button, Chip, Icon, Notice, TextField } from "../ui";

const KIND_LABEL: Record<AgentOut["kind"], string> = {
  local: "Local",
  managed: "Platform",
  byok: "Your key",
  custom_endpoint: "Custom endpoint",
  platform_gpu: "Platform GPU",
};

export function AgentRow({ agent }: { agent: AgentOut }) {
  const [test, { isLoading: testing }] = useTestAgentMutation();
  const [update, { isLoading: updating }] = useUpdateAgentMutation();
  const [remove, { isLoading: removing }] = useDeleteAgentMutation();
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [panel, setPanel] = useState<"none" | "rotate" | "delete" | "allow">("none");
  const [putPolicy, { isLoading: allowing }] = usePutEgressPolicyMutation();
  const { org } = useWorkspace();

  async function allowExternal() {
    if (!org) return;
    const r = await putPolicy({ orgId: org.id, egressPolicyIn: { policy: "any" } });
    if ("error" in r) setResult({ ok: false, text: errorMessage(r.error) });
    else setPanel("none");
  }

  async function runTest() {
    setResult(null);
    const r = await test({ agentId: agent.id });
    setResult(
      "error" in r
        ? { ok: false, text: errorMessage(r.error) }
        : { ok: r.data.ok, text: r.data.ok ? "Connection works." : r.data.detail },
    );
  }

  async function rotate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const apiKey = String(new FormData(form).get("api_key"));
    const r = await update({ agentId: agent.id, agentUpdate: { api_key: apiKey } });
    if ("error" in r) {
      setResult({ ok: false, text: errorMessage(r.error) });
      return;
    }
    form.reset();
    setPanel("none");
    setResult({ ok: true, text: "Key replaced." });
  }

  return (
    <div className="overflow-hidden border border-outline-variant bg-surface">
      <div className="flex flex-wrap items-center gap-4 p-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <h3 className="truncate font-bold text-primary">{agent.model}</h3>
            <Chip tone={agent.is_platform ? "neutral" : "primary"}>{KIND_LABEL[agent.kind]}</Chip>
            {agent.org_id && (
              <Chip tone="neutral" icon="groups">
                Shared
              </Chip>
            )}
            {agent.egress_blocked && (
              <Chip tone="warning" icon="block">
                Blocked by company policy
              </Chip>
            )}
            {agent.is_default && (
              <Chip tone="success" icon="check_circle">
                Default
              </Chip>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-sm text-on-surface-variant">
            <span>{agent.provider}</span>
            {agent.base_url && <span className="truncate">{agent.base_url}</span>}
            {agent.key_last4 && <span className="font-mono">•••• {agent.key_last4}</span>}
            {agent.last_verified_at && (
              <span>Verified {new Date(agent.last_verified_at).toLocaleDateString("en")}</span>
            )}
          </div>
          {agent.egress_blocked && org?.role !== "admin" && (
            <p className="mt-1 text-sm text-on-surface-variant">
              Ask your admin to allow external models.
            </p>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button variant="secondary" icon="wifi_tethering" loading={testing} onClick={runTest}>
            Test connection
          </Button>
          {agent.egress_blocked && org?.role === "admin" && (
            <Button variant="secondary" icon="lock_open" onClick={() => setPanel("allow")}>
              Allow external models
            </Button>
          )}
          {!agent.is_platform && (
            <>
              {!agent.is_default && (
                <Button
                  variant="secondary"
                  icon="star"
                  loading={updating}
                  onClick={() => update({ agentId: agent.id, agentUpdate: { is_default: true } })}
                >
                  Make default
                </Button>
              )}
              <Button
                variant="secondary"
                icon="key"
                onClick={() => setPanel(panel === "rotate" ? "none" : "rotate")}
              >
                Replace key
              </Button>
              <Button
                variant="secondary"
                icon="delete"
                onClick={() => setPanel(panel === "delete" ? "none" : "delete")}
              >
                Delete
              </Button>
            </>
          )}
        </div>
      </div>
      {result && (
        <div className="px-4 pb-4">
          <Notice tone={result.ok ? "success" : "error"}>{result.text}</Notice>
        </div>
      )}
      {panel === "rotate" && (
        <form
          method="post"
          onSubmit={rotate}
          className="flex flex-wrap items-end gap-3 border-t border-outline-variant bg-surface-container-low p-4"
        >
          <div className="min-w-64 flex-1">
            <TextField
              id={`key-${agent.id}`}
              name="api_key"
              label="New API key"
              type="password"
              autoComplete="off"
              required
            />
          </div>
          <Button type="submit" loading={updating}>
            Replace
          </Button>
        </form>
      )}
      {panel === "allow" && (
        <div className="flex items-center gap-3 border-t border-outline-variant bg-surface-container-low p-4">
          <Icon name="warning" className="text-error" />
          <span className="flex-1 text-sm">
            Allowing external providers sends document excerpts and questions to the provider.
            Allow?
          </span>
          <Button loading={allowing} onClick={allowExternal}>
            Allow
          </Button>
          <Button variant="secondary" onClick={() => setPanel("none")}>
            Cancel
          </Button>
        </div>
      )}
      {panel === "delete" && (
        <div className="flex items-center gap-3 border-t border-outline-variant bg-surface-container-low p-4">
          <Icon name="warning" className="text-error" />
          <span className="flex-1 text-sm">Delete this agent and its stored key?</span>
          <Button variant="danger" loading={removing} onClick={() => remove({ agentId: agent.id })}>
            Confirm delete
          </Button>
          <Button variant="secondary" onClick={() => setPanel("none")}>
            Keep
          </Button>
        </div>
      )}
    </div>
  );
}
