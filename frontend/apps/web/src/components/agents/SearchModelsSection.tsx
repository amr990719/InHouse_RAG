"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  useAddModelMutation,
  useDeleteModelMutation,
  useDeleteCollectionMutation,
  useGetEmbeddingQuery,
  usePutEmbeddingMutation,
  useReindexMutation,
  useWorkspace,
} from "@inhouse/api-client";
import { SecretField } from "@/components/AuthForm";
import { Button, Chip, EmptyState, Icon, Notice, SelectField, TextField } from "@/components/ui";
import { Section, SectionSkeleton } from "@/components/settings/bits";

type Provider = "openai" | "google" | "custom";
const EXAMPLES: Record<Provider, string> = {
  openai: "text-embedding-3-large",
  google: "gemini-embedding-001",
  custom: "bge-m3",
};

export function SearchModelsSection() {
  const { org } = useWorkspace();
  const orgId = org?.id ?? "";
  const { data, isLoading, error: loadError } = useGetEmbeddingQuery({ orgId }, { skip: !org });
  const [put, { isLoading: saving }] = usePutEmbeddingMutation();
  const [reindex, { isLoading: reindexing }] = useReindexMutation();
  const [dropCollection, { isLoading: dropping }] = useDeleteCollectionMutation();
  const [confirmKey, setConfirmKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [queued, setQueued] = useState<number | null>(null);
  const [addModel, { isLoading: adding }] = useAddModelMutation();
  const [deleteModel, { isLoading: deletingModel }] = useDeleteModelMutation();
  const [confirmModel, setConfirmModel] = useState<string | null>(null);
  const [modelError, setModelError] = useState<string | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [consent, setConsent] = useState(false);
  const [provider, setProvider] = useState<Provider>("openai");

  async function removeModel(modelId: string) {
    setModelError(null);
    const r = await deleteModel({ orgId, modelId });
    setConfirmModel(null);
    if ("error" in r) setModelError(errorMessage(r.error));
  }

  async function submitModel(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const apiKey = String(f.get("api_key") ?? "");
    const baseUrl = String(f.get("base_url") ?? "");
    setAddError(null);
    const r = await addModel({
      orgId,
      modelIn: {
        provider,
        model: String(f.get("model") ?? "").trim(),
        api_key: apiKey || null,
        base_url: provider === "custom" ? baseUrl.trim() || null : null,
        consent: true,
      },
    });
    if ("error" in r) {
      setAddError(errorMessage(r.error));
    } else {
      form.reset(); // the key must not linger in the form
      setConsent(false);
      setShowForm(false);
    }
  }

  async function removeVectors(key: string) {
    setError(null);
    const r = await dropCollection({ orgId, key });
    setConfirmKey(null);
    if ("error" in r) setError(errorMessage(r.error));
  }

  async function makeDefault(key: string) {
    setError(null);
    const r = await put({ orgId, embeddingIn: { key } });
    if ("error" in r) setError(errorMessage(r.error));
  }

  async function runReindex() {
    setError(null);
    setQueued(null);
    const r = await reindex({ orgId });
    if ("error" in r) setError(errorMessage(r.error));
    else setQueued(r.data.queued);
  }

  if (isLoading || !data) {
    return loadError ? (
      <Notice tone="error">{errorMessage(loadError)}</Notice>
    ) : (
      <SectionSkeleton />
    );
  }
  const target =
    provider === "custom" ? "this endpoint" : provider === "openai" ? "OpenAI" : "Google";
  const addButton = (
    <Button icon="add" onClick={() => setShowForm(true)}>
      Add search model
    </Button>
  );

  return (
    <div className="space-y-6">
      {!showForm && <div className="flex justify-end">{addButton}</div>}
      {showForm && (
        <form
          method="post"
          onSubmit={submitModel}
          className="space-y-4 border border-outline-variant bg-surface p-6"
        >
          <h2 className="font-headline text-xl font-bold text-primary">Add a search model</h2>
          <p className="text-sm text-on-surface-variant">
            Your key is stored encrypted and is never shown again, only its last 4 characters. The
            model is tested once when saved to detect its dimensions.
          </p>
          {addError && <Notice tone="error">{addError}</Notice>}
          <div className="grid gap-4 md:grid-cols-2">
            <SelectField
              id="model-kind"
              label="Type"
              value={provider === "custom" ? "custom" : "byok"}
              onChange={(e) => setProvider(e.target.value === "custom" ? "custom" : "openai")}
              options={[
                { value: "byok", label: "Provider API key" },
                { value: "custom", label: "Custom endpoint (OpenAI-compatible)" },
              ]}
            />
            {provider !== "custom" ? (
              <SelectField
                id="model-provider"
                name="provider"
                label="Provider"
                value={provider}
                onChange={(e) => setProvider(e.target.value === "google" ? "google" : "openai")}
                options={[
                  { value: "openai", label: "OpenAI (OpenAI)" },
                  { value: "google", label: "Google (Gemini)" },
                ]}
              />
            ) : (
              <TextField
                id="model-base-url"
                name="base_url"
                type="url"
                label="Base URL"
                placeholder="https://llm.example.org/v1"
                required
              />
            )}
            <TextField
              id="model-name"
              name="model"
              label="Model"
              placeholder={`e.g. ${EXAMPLES[provider]}`}
              hint={provider !== "custom" ? `Example: ${EXAMPLES[provider]}` : undefined}
              autoComplete="off"
              required
            />
            <SecretField
              id="model-key"
              name="api_key"
              label="API key"
              autoComplete="off"
              spellCheck={false}
              hint={
                provider === "custom"
                  ? "The key your endpoint expects. The URL must use https."
                  : `A ${provider === "google" ? "Google" : "OpenAI"} API key.`
              }
              required
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-on-surface">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="size-4 accent-primary"
            />
            I confirm that document text may be sent to {target} whenever documents are indexed or
            searched.
          </label>
          <div className="flex gap-2">
            <Button type="submit" icon="add" loading={adding} disabled={!consent}>
              Add
            </Button>
            <Button type="button" variant="secondary" onClick={() => setShowForm(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {modelError && <Notice tone="error">{modelError}</Notice>}
      {error && <Notice tone="error">{error}</Notice>}
      {data.options.length === 0 && (
        <EmptyState
          icon="search"
          title="No search models"
          text="Add a search model to get started."
        />
      )}
      <div className="space-y-3">
        {data.options.map((o) => {
          const company = o.source === "company" && o.id;
          const current = o.key === data.current;
          return (
            <div key={o.key} className="overflow-hidden border border-outline-variant bg-surface">
              <div className="flex flex-wrap items-center gap-4 p-4">
                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <h3 className="truncate font-bold text-primary">{o.model}</h3>
                    <Chip tone={company ? "primary" : "neutral"}>
                      {company ? "Your model" : "Platform"}
                    </Chip>
                    {current && (
                      <Chip tone="success" icon="check_circle">
                        Default for new folders
                      </Chip>
                    )}
                  </div>
                  <div className="text-sm text-on-surface-variant">{o.dimensions} dimensions</div>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  {!current && (
                    <Button
                      variant="secondary"
                      icon="star"
                      loading={saving}
                      onClick={() => void makeDefault(o.key)}
                    >
                      Make default
                    </Button>
                  )}
                  {company && (
                    <Button
                      variant="secondary"
                      icon="delete"
                      disabled={current}
                      title={
                        current ? "This model is in use. Select another default first." : undefined
                      }
                      onClick={() => setConfirmModel(confirmModel === o.id ? null : (o.id ?? null))}
                    >
                      Remove
                    </Button>
                  )}
                </div>
              </div>
              {company && confirmModel === o.id && (
                <div className="flex items-center gap-3 border-t border-outline-variant bg-surface-container-low p-4">
                  <Icon name="warning" className="text-error" />
                  <span className="flex-1 text-sm">
                    Removing a model does not delete documents. Groups that use it keep their
                    vectors until you remove it from the folder.
                  </span>
                  <Button
                    variant="danger"
                    loading={deletingModel}
                    onClick={() => void removeModel(o.id as string)}
                  >
                    Confirm delete
                  </Button>
                  <Button variant="secondary" onClick={() => setConfirmModel(null)}>
                    Keep
                  </Button>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <details className="border border-outline-variant bg-surface p-4">
        <summary className="cursor-pointer font-bold text-primary">Advanced</summary>
        <div className="mt-4 space-y-6">
          <Section title="Indexed collections">
            {data.collections.length === 0 ? (
              <p className="text-sm text-on-surface-variant">Nothing indexed yet.</p>
            ) : (
              <ul className="space-y-1 text-sm">
                {data.collections.map((c) => (
                  <li key={c.key} className="flex justify-between gap-4">
                    <span className="break-all">{c.key}</span>
                    <span className="flex items-center gap-3">
                      <span className="text-on-surface-variant">{c.points} points</span>
                      {c.key !== data.current &&
                        (confirmKey === c.key ? (
                          <>
                            <Button
                              variant="secondary"
                              icon="delete"
                              loading={dropping}
                              onClick={() => void removeVectors(c.key)}
                            >
                              Confirm delete
                            </Button>
                            <Button variant="secondary" onClick={() => setConfirmKey(null)}>
                              Cancel
                            </Button>
                          </>
                        ) : (
                          <Button
                            variant="secondary"
                            icon="delete"
                            onClick={() => setConfirmKey(c.key)}
                          >
                            Delete vectors
                          </Button>
                        ))}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-sm text-on-surface-variant">
              Deleting a model's vectors cannot be undone. Documents indexed only with that model
              are no longer searchable until you reindex them. Your files are not deleted.
            </p>
            <p className="text-sm text-on-surface-variant">
              Reindexing indexes every document with all of its group&apos;s models.
            </p>
            {queued !== null && <Notice tone="success">{queued} documents queued</Notice>}
            <Button
              variant="secondary"
              icon="refresh"
              loading={reindexing}
              onClick={() => void runReindex()}
            >
              Reindex all documents
            </Button>
          </Section>
        </div>
      </details>
    </div>
  );
}
