"use client";

import { useState, type FormEvent } from "react";
import {
  EXTERNAL_PROVIDERS,
  errorMessage,
  useCreateAgentMutation,
  useMeQuery,
  useWorkspace,
} from "@inhouse/api-client";
import { SecretField } from "../AuthForm";
import { Button, Notice, SelectField, TextField } from "../ui";

const PROVIDERS = EXTERNAL_PROVIDERS.map((p) => ({
  value: p.id,
  label: `${p.name} (${p.company})`,
}));

export function AddAgentForm({ onDone }: { onDone: () => void }) {
  const [create, { isLoading }] = useCreateAgentMutation();
  const { org } = useWorkspace();
  const me = useMeQuery();
  const canShare = org !== null && org.role !== "member";
  // A company has no personal agents (backend 403): its admins always add to the workspace.
  const company = canShare && org !== null && org.id !== me.data?.id;
  const [kind, setKind] = useState<"byok" | "custom_endpoint">("byok");
  const [provider, setProvider] = useState<string>(EXTERNAL_PROVIDERS[0]?.id ?? "");
  const info = EXTERNAL_PROVIDERS.find((p) => p.id === provider);
  const [error, setError] = useState<string | null>(null);
  const needsConsent = company && kind === "byok";
  const [consent, setConsent] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    setError(null);
    const result = await create({
      agentCreate: {
        kind,
        provider: kind === "byok" ? String(data.get("provider")) : "custom",
        model: String(data.get("model")),
        api_key: String(data.get("api_key")),
        base_url: kind === "custom_endpoint" ? String(data.get("base_url")) : null,
        is_default: data.get("is_default") === "on",
        org_id: (company ? org?.id : String(data.get("org_id") ?? "")) || null,
        ...(needsConsent ? { consent: true } : {}),
      },
    });
    if ("error" in result) {
      setError(errorMessage(result.error));
      return;
    }
    form.reset(); // the key must not linger in the form
    onDone();
  }

  return (
    <form
      method="post"
      onSubmit={submit}
      className="space-y-4 border border-outline-variant bg-surface p-6"
    >
      <h2 className="font-headline text-xl font-bold text-primary">Add an agent</h2>
      <p className="text-sm text-on-surface-variant">
        Your key is stored encrypted and is never shown again, only its last 4 characters. It is not
        tested when saved: a wrong key shows up as an error in the chat.
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="grid gap-4 md:grid-cols-2">
        <SelectField
          id="kind"
          label="Type"
          value={kind}
          onChange={(e) => setKind(e.target.value as typeof kind)}
          options={[
            { value: "byok", label: "Provider API key" },
            { value: "custom_endpoint", label: "Custom endpoint (OpenAI-compatible)" },
          ]}
        />
        {kind === "byok" ? (
          <SelectField
            id="provider"
            name="provider"
            label="Provider"
            options={PROVIDERS}
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
          />
        ) : (
          <TextField
            id="base_url"
            name="base_url"
            label="Base URL"
            placeholder="https://llm.example.org/v1"
            type="url"
            required
          />
        )}
        <TextField
          id="model"
          name="model"
          label="Model"
          placeholder={`e.g. ${info?.models[0] ?? "gpt-4o-mini"}`}
          hint={kind === "byok" && info ? `Examples: ${info.models.join(", ")}` : undefined}
          required
        />
        <SecretField
          id="api_key"
          name="api_key"
          label="API key"
          autoComplete="off"
          spellCheck={false}
          hint={
            kind === "custom_endpoint"
              ? "The key your endpoint expects. The URL must use https."
              : `A ${info?.company ?? "provider"} API key.`
          }
          required
        />
      </div>
      {kind === "byok" && info && (
        <p className="text-xs text-on-surface-variant">
          Get a key at{" "}
          <a
            href={info.keyUrl}
            target="_blank"
            rel="noreferrer"
            className="font-semibold text-primary underline"
          >
            {info.keyUrl.replace("https://", "")}
          </a>
          .
        </p>
      )}
      {needsConsent && (
        <label className="flex items-center gap-2 text-sm text-on-surface">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="size-4 accent-primary"
          />
          I confirm that document excerpts and questions may be sent to{" "}
          {info?.name ?? "the provider"} with this key.
        </label>
      )}
      {canShare && org && !company && (
        <SelectField
          id="org_id"
          name="org_id"
          label="Share with"
          options={[
            { value: "", label: "Only me" },
            { value: org.id, label: "Everyone in my workspace" },
          ]}
        />
      )}
      <label className="flex items-center gap-2 text-sm text-on-surface">
        <input type="checkbox" name="is_default" className="size-4 accent-primary" />
        Use as my default agent
      </label>
      <div className="flex gap-2">
        <Button type="submit" icon="add" loading={isLoading} disabled={needsConsent && !consent}>
          Add
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
