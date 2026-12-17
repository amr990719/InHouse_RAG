"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  useCreateGroupMutation,
  useGetEmbeddingQuery,
  useWorkspace,
  type GroupOut,
} from "@inhouse/api-client";
import { useLimitHandler } from "@/lib/tenant";
import { Button, IconTile, Notice, TextField } from "../ui";

export function GroupList({
  groups,
  selectedId,
  onSelect,
}: {
  groups: GroupOut[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const [create, { isLoading }] = useCreateGroupMutation();
  const [error, setError] = useState<string | null>(null);
  const limit = useLimitHandler();
  const { org } = useWorkspace();
  const admin = org?.role === "admin";
  const { data: emb } = useGetEmbeddingQuery({ orgId: org?.id ?? "" }, { skip: !admin });

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const name = String(f.get("name")).trim();
    if (!name) return;
    const models = f.getAll("models").map(String);
    if (emb && (models.length < 1 || models.length > 5)) {
      setError("Choose 1 to 5 search models.");
      return;
    }
    setError(null);
    const r = await create({ groupCreate: { name, embedding_models: emb ? models : null } });
    if ("error" in r) {
      if (!limit(r.error)) setError(errorMessage(r.error));
      return;
    }
    form.reset();
    onSelect(r.data.id);
  }

  return (
    <div className="space-y-3">
      {org?.can_write && (
        <form
          method="post"
          onSubmit={submit}
          className="space-y-3 border border-outline-variant bg-surface-container-lowest p-4"
        >
          <TextField
            id="group-name"
            name="name"
            label="New note group"
            placeholder="e.g. Biology 101"
            required
          />
          {emb && (
            <fieldset className="space-y-1 text-sm">
              <legend className="mb-1 font-bold">Search models</legend>
              {emb.options.map((o) => (
                <label key={`${o.key}-${emb.current}`} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    name="models"
                    value={o.key}
                    defaultChecked={o.key === emb.current}
                  />
                  {o.model}
                  {o.source === "company" ? " (company)" : ""}
                </label>
              ))}
            </fieldset>
          )}
          {error && <Notice tone="error">{error}</Notice>}
          <Button type="submit" icon="add" loading={isLoading} className="w-full">
            Create group
          </Button>
        </form>
      )}
      {groups.length > 0 && (
        <p className="pt-2 text-[11px] font-semibold tracking-[0.2em] text-on-surface-variant uppercase">
          Note groups · {groups.length}
        </p>
      )}
      {groups.length === 0 && (
        <p className="border border-dashed border-outline-variant p-4 text-sm text-on-surface-variant">
          No groups yet. Name one above to get started.
        </p>
      )}
      {groups.map((g) => (
        <button
          key={g.id}
          type="button"
          onClick={() => onSelect(g.id)}
          aria-current={g.id === selectedId ? "true" : undefined}
          className={`group flex w-full items-center gap-3 border p-3 text-left transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
            g.id === selectedId
              ? "border-primary bg-surface-container-lowest shadow-card"
              : "border-outline-variant bg-surface-container-lowest hover:border-outline hover:shadow-card"
          }`}
        >
          <IconTile
            icon={g.id === selectedId ? "folder_open" : "folder"}
            size="sm"
            tone={g.id === selectedId ? "solid" : "soft"}
          />
          <span className="min-w-0 flex-1">
            <span className="block truncate font-bold text-primary">{g.name}</span>
          </span>
          <span
            aria-hidden
            className={`icon !text-lg transition-transform ${
              g.id === selectedId
                ? "text-primary"
                : "text-outline-variant group-hover:translate-x-0.5 group-hover:text-outline"
            }`}
          >
            chevron_right
          </span>
        </button>
      ))}
    </div>
  );
}
