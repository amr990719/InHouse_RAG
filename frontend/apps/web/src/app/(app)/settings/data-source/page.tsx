"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  useDeleteDataSourceMutation,
  useGetDataSourceQuery,
  usePutDataSourceMutation,
  useTestDataSourceMutation,
  useWorkspace,
} from "@inhouse/api-client";
import { SecretField } from "@/components/AuthForm";
import { Button, Chip, Notice, TextField } from "@/components/ui";
import { Banner, Section, SectionSkeleton, formatDate } from "@/components/settings/bits";

const TONE = {
  healthy: "success",
  unhealthy: "error",
  pending: "neutral",
  disabled: "neutral",
} as const;

export default function DataSourcePage() {
  const { org } = useWorkspace();
  const orgId = org?.id ?? "";
  const {
    data: ds,
    isLoading,
    error: loadError,
  } = useGetDataSourceQuery({ orgId }, { skip: !org });
  const [put, { isLoading: saving }] = usePutDataSourceMutation();
  const [test, { isLoading: testing }] = useTestDataSourceMutation();
  const [del, { isLoading: deleting }] = useDeleteDataSourceMutation();
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    const key = String(f.get("api_key") ?? "").trim();
    const collection = String(f.get("collection") ?? "").trim();
    const r = await put({
      orgId,
      dataSourceIn: {
        url: String(f.get("url")).trim(),
        api_key: key || null,
        collection: collection || null,
      },
    });
    if ("error" in r) setError(errorMessage(r.error));
  }

  async function run(fn: () => Promise<{ error?: unknown }>) {
    setError(null);
    const r = await fn();
    if (r.error) setError(errorMessage(r.error));
  }

  if (isLoading) return <SectionSkeleton />;
  if (loadError) return <Notice tone="error">{errorMessage(loadError)}</Notice>;

  return (
    <div className="space-y-6">
      <Section
        title="Where your vectors live"
        aside={
          ds ? <Chip tone={TONE[ds.status]}>{ds.status}</Chip> : <Chip tone="primary">managed</Chip>
        }
      >
        <p className="text-sm text-on-surface-variant">
          {ds
            ? "Document embeddings are stored in your own Qdrant. If it is unreachable, chat and upload stop; we never fall back to our store."
            : "Managed: embeddings are stored in our platform Qdrant, in a collection only your workspace can reach. Connect your own Qdrant below if you need to hold the vectors yourself."}
        </p>
        {ds && (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-8 gap-y-1 text-sm">
            <dt className="text-on-surface-variant">URL</dt>
            <dd className="break-all">{ds.url}</dd>
            <dt className="text-on-surface-variant">Collection</dt>
            <dd>{ds.collection}</dd>
            <dt className="text-on-surface-variant">API key</dt>
            <dd>{ds.key_last4 ? `saved, ends in ${ds.key_last4}` : "none"}</dd>
            <dt className="text-on-surface-variant">Last checked</dt>
            <dd>{formatDate(ds.last_checked_at)}</dd>
          </dl>
        )}
        {ds?.last_error && <Notice tone="error">{ds.last_error}</Notice>}
        {error && <Notice tone="error">{error}</Notice>}
        {ds && (
          <div className="flex flex-wrap gap-3">
            <Button
              variant="secondary"
              icon="network_check"
              loading={testing}
              onClick={() => void run(() => test({ orgId }))}
            >
              Test connection
            </Button>
            <Button
              variant="danger"
              icon="delete"
              loading={deleting}
              onClick={() => void run(() => del({ orgId }))}
            >
              Switch back to managed
            </Button>
          </div>
        )}
      </Section>

      <Section title={ds ? "Replace your Qdrant" : "Use your own Qdrant"}>
        <Banner>
          Changing the data source does not move existing vectors. Documents must be re-indexed into
          the new store before chat can find them.
        </Banner>
        <form method="post" onSubmit={submit} className="space-y-4">
          <TextField
            id="ds-url"
            name="url"
            type="url"
            label="Qdrant URL"
            placeholder="https://qdrant.example.com:6333"
            hint="Must be https and publicly reachable."
            required
          />
          <SecretField
            id="ds-key"
            name="api_key"
            label="API key"
            autoComplete="off"
            hint="Never shown again after saving."
          />
          <TextField id="ds-collection" name="collection" label="Collection (optional)" />
          <Button type="submit" icon="save" loading={saving}>
            Save and connect
          </Button>
        </form>
      </Section>
    </div>
  );
}
