"use client";

import Link from "next/link";
import { useState } from "react";
import {
  errorMessage,
  useAddGroupModelMutation,
  useGetGroupEmbeddingsQuery,
  useReindexGroupMutation,
  useRemoveGroupModelMutation,
  type GroupOut,
} from "@inhouse/api-client";
import { Button, Chip, Notice, SelectField } from "../ui";

/** Embedding models of one group: status for everyone, changes for admins. */
export function SearchModels({ group }: { group: GroupOut }) {
  const groupId = group.id;
  // In a private folder the models are the company's default; only admins change models.
  const admin = group.my_access === "write" && group.visibility !== "private";
  const [poll, setPoll] = useState(0);
  const { data } = useGetGroupEmbeddingsQuery({ groupId }, { pollingInterval: poll });
  const [add, { isLoading: adding }] = useAddGroupModelMutation();
  const [remove, { isLoading: removing }] = useRemoveGroupModelMutation();
  const [reindex, { isLoading: retrying }] = useReindexGroupMutation();
  const [started, setStarted] = useState(false);
  const [pick, setPick] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const building = data?.models.some((m) => m.status === "building") ?? false;
  const wanted = building ? 3000 : 0;
  if (wanted !== poll) setPoll(wanted);
  if (!data) return null;
  const choice = data.available.some((a) => a.key === pick) ? pick : (data.available[0]?.key ?? "");

  async function run(p: Promise<{ error?: unknown }>) {
    setError(null);
    const r = await p;
    if (r.error) setError(errorMessage(r.error));
    return !r.error;
  }

  return (
    <section className="space-y-3 border border-outline-variant bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-sm font-bold">Search models</h3>
        {admin && (
          <Button
            variant="secondary"
            icon="refresh"
            loading={retrying}
            onClick={async () => {
              setStarted(false);
              setStarted(await run(reindex({ groupId })));
            }}
          >
            Reindex folder
          </Button>
        )}
      </div>
      {started && (
        <p role="status" className="text-sm text-on-surface-variant">
          Reindexing started.
        </p>
      )}
      <ul className="space-y-2 text-sm">
        {data.models.map((m) => (
          <li key={m.key} className="flex flex-wrap items-center gap-2">
            <span className="min-w-0 break-all">{m.model}</span>
            {m.status === "ready" && <Chip tone="success">Ready</Chip>}
            {m.status === "building" && (
              <Chip tone="primary" icon="sync">
                Building {m.indexed}/{m.total}
              </Chip>
            )}
            {m.status === "failed" && <Chip tone="error">Failed</Chip>}
            {m.status === "failed" && m.error && (
              <span className="text-on-surface-variant">{m.error}</span>
            )}
            {admin && (
              <span className="flex flex-wrap items-center gap-2">
                {m.status === "failed" && (
                  <Button
                    variant="secondary"
                    icon="refresh"
                    loading={retrying}
                    onClick={() => void run(reindex({ groupId }))}
                  >
                    Retry
                  </Button>
                )}
                {confirm === m.key ? (
                  <>
                    <Button
                      variant="danger"
                      loading={removing}
                      onClick={async () => {
                        await run(remove({ groupId, key: m.key }));
                        setConfirm(null);
                      }}
                    >
                      Confirm remove
                    </Button>
                    <Button variant="secondary" onClick={() => setConfirm(null)}>
                      Cancel
                    </Button>
                  </>
                ) : (
                  <Button
                    variant="secondary"
                    icon="delete"
                    disabled={data.models.length <= 1}
                    title={
                      data.models.length <= 1 ? "A folder needs at least one model." : undefined
                    }
                    onClick={() => setConfirm(m.key)}
                  >
                    Remove
                  </Button>
                )}
              </span>
            )}
          </li>
        ))}
      </ul>
      {confirm && (
        <p className="text-sm text-on-surface-variant">
          This deletes this folder&apos;s search data for this model. Documents stay.
        </p>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {!admin && (
        <p className="text-sm text-on-surface-variant">Your admin manages search models.</p>
      )}
      {admin && data.available.length > 0 && (
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <SelectField
              id="group-add-model"
              label="Add model"
              value={choice}
              onChange={(e) => setPick(e.target.value)}
              options={data.available.map((a) => ({
                value: a.key,
                label: a.source === "company" ? `${a.model} (company)` : a.model,
              }))}
            />
          </div>
          <Button
            icon="add"
            loading={adding}
            disabled={!choice}
            onClick={() => void run(add({ groupId, groupModelIn: { key: choice } }))}
          >
            Add
          </Button>
        </div>
      )}
      {admin && data.available.length === 0 && (
        <p className="text-sm text-on-surface-variant">
          No other search models yet. Add one under{" "}
          <Link href="/agents" className="font-bold text-primary underline">
            Agents &gt; Search models
          </Link>
          . Chat models such as Claude are not search models and need no indexing.
        </p>
      )}
    </section>
  );
}
