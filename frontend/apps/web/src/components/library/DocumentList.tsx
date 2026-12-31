"use client";

import Link from "next/link";
import { useLimitHandler } from "@/lib/tenant";
import { useRef, useState } from "react";
import {
  errorMessage,
  useDeleteDocumentMutation,
  useDeleteGroupMutation,
  useListDocumentsQuery,
  useUploadFileMutation,
  type DocumentOut,
  useMeQuery,
  type GroupOut,
} from "@inhouse/api-client";
import { Button, Chip, EmptyState, Icon, Notice, Skeleton } from "../ui";
import { DropZone } from "./DropZone";
import { SearchModels } from "./SearchModels";
import { SplitReport } from "./SplitReport";

const STATUS: Record<
  DocumentOut["status"],
  { label: string; tone: "neutral" | "primary" | "success" | "error"; icon: string; hint: string }
> = {
  uploaded: { label: "Queued", tone: "neutral", icon: "schedule", hint: "Waiting to be read" },
  processing: {
    label: "Indexing",
    tone: "primary",
    icon: "sync",
    hint: "Being read; chat can't use it yet",
  },
  indexed: { label: "Ready", tone: "success", icon: "check_circle", hint: "Ready for chat" },
  failed: { label: "Failed", tone: "error", icon: "error", hint: "Could not be read" },
  deleting: { label: "Deleting", tone: "neutral", icon: "delete", hint: "Being removed" },
  deleted: { label: "Deleted", tone: "neutral", icon: "delete", hint: "Removed" },
};

const ALLOWED = /\.(pdf|docx|csv|txt|md)$/i;

const PENDING = new Set<DocumentOut["status"]>(["uploaded", "processing", "deleting"]);

/** File-type label for the row tile. */
function kind(filename: string): string {
  const ext = filename.split(".").pop()?.toUpperCase() ?? "";
  return ext === "DOCX" ? "DOC" : ext.slice(0, 4);
}

function size(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function DocumentList({
  group,
  onGroupDeleted,
}: {
  group: GroupOut;
  onGroupDeleted: () => void;
}) {
  const [poll, setPoll] = useState(0);
  const { data: docs, isLoading } = useListDocumentsQuery(
    { groupId: group.id },
    { pollingInterval: poll },
  );
  const [upload, { isLoading: uploading }] = useUploadFileMutation();
  const limit = useLimitHandler();
  const [remove] = useDeleteDocumentMutation();
  const [removeGroup, { isLoading: removingGroup }] = useDeleteGroupMutation();
  const [error, setError] = useState<string | null>(null);
  const [confirmGroup, setConfirmGroup] = useState(false);
  const [confirmDoc, setConfirmDoc] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const canWrite = group.my_access === "write";
  const { data: me } = useMeQuery();

  // Poll while anything is still being indexed, tested or deleted.
  const pending = docs?.some((d) => PENDING.has(d.status) || d.split?.testing) ?? false;
  if (pending !== poll > 0) setPoll(pending ? 2500 : 0);

  // Used by both the file picker and drag-and-drop.
  async function onFiles(files: File[]) {
    const problems: string[] = [];
    for (const file of files) {
      if (!ALLOWED.test(file.name)) {
        problems.push(`${file.name}: Only PDF, Word (.docx), CSV, .txt and .md files work.`);
        continue;
      }
      const form = new FormData();
      form.append("file", file);
      const r = await upload({ groupId: group.id, form });
      if ("error" in r && !limit(r.error)) problems.push(`${file.name}: ${errorMessage(r.error)}`);
    }
    setError(problems.length ? problems.join("\n") : null);
    if (input.current) input.current.value = "";
  }

  const readyCount = docs?.filter((d) => d.status === "indexed").length ?? 0;
  const indexingCount =
    docs?.filter((d) => d.status === "uploaded" || d.status === "processing").length ?? 0;
  const failedCount = docs?.filter((d) => d.status === "failed").length ?? 0;
  const stats = [
    { label: "Documents", value: docs?.length ?? 0, icon: "description" },
    { label: "Ready for chat", value: readyCount, icon: "check_circle" },
    { label: "Indexing", value: indexingCount, icon: "sync" },
    { label: "Failed", value: failedCount, icon: "error" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold tracking-[0.2em] text-secondary uppercase">
            {group.visibility === "private" ? "Private folder" : "Folder"}
          </p>
          <h2 className="min-w-0 font-headline text-2xl font-extrabold tracking-tight break-words text-primary">
            {group.name}
          </h2>
        </div>
        <div className="flex flex-wrap gap-2">
          {readyCount > 0 && me?.can_chat && (
            <Link
              href={`/chat?folder=${group.id}`}
              className="inline-flex items-center justify-center gap-2 bg-primary px-5 py-2.5 text-sm font-bold text-on-primary shadow-sm transition-all hover:bg-primary-container hover:shadow-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              <Icon name="forum" />
              Chat with this folder
            </Link>
          )}
          <input
            ref={input}
            type="file"
            multiple
            accept=".pdf,.docx,.csv,.txt,.md"
            className="hidden"
            onChange={(e) => void onFiles(Array.from(e.target.files ?? []))}
          />
          {canWrite && (
            <Button icon="upload_file" loading={uploading} onClick={() => input.current?.click()}>
              Upload documents
            </Button>
          )}
          {canWrite && (
            <Button
              variant="secondary"
              icon="delete"
              onClick={() => setConfirmGroup(!confirmGroup)}
            >
              Delete folder
            </Button>
          )}
        </div>
      </div>
      {docs && docs.length > 0 && (
        <dl className="grid grid-cols-2 gap-px border border-outline-variant bg-outline-variant sm:grid-cols-4">
          {stats.map((st) => (
            <div key={st.label} className="flex items-center gap-3 bg-surface-container-lowest p-4">
              <Icon name={st.icon} className="!text-xl text-outline" />
              <div>
                <dt className="text-xs text-on-surface-variant">{st.label}</dt>
                <dd className="font-headline text-xl font-extrabold text-primary">{st.value}</dd>
              </div>
            </div>
          ))}
        </dl>
      )}
      {confirmGroup && (
        <div className="flex items-center gap-3 border border-outline-variant bg-surface p-4">
          <Icon name="warning" className="text-error" />
          <span className="min-w-0 flex-1 text-sm">
            Delete this folder, all of its documents and its chats? This cannot be undone.
          </span>
          <Button variant="secondary" onClick={() => setConfirmGroup(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            loading={removingGroup}
            onClick={async () => {
              await removeGroup({ groupId: group.id });
              onGroupDeleted();
            }}
          >
            Confirm delete
          </Button>
        </div>
      )}
      {canWrite && (
        <DropZone
          onFiles={(files) => void onFiles(files)}
          onBrowse={() => input.current?.click()}
          disabled={uploading}
        />
      )}
      {!canWrite && (
        <p className="border border-outline-variant bg-surface px-3 py-2 text-sm text-on-surface-variant">
          Documents are managed by your company admins.
        </p>
      )}
      <SearchModels group={group} />
      {uploading && <Notice tone="success">Uploading… files are indexed in the background.</Notice>}
      {error && (
        <Notice tone="error">
          <span className="whitespace-pre-line">{error}</span>
        </Notice>
      )}
      {isLoading && (
        <div className="space-y-3" aria-label="Loading">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      )}
      {docs?.length === 0 && (
        <EmptyState
          icon="description"
          title="No documents yet"
          text="Upload a PDF, Word, CSV, .txt or .md file to start asking questions about it."
          action={
            canWrite ? (
              <Button icon="upload_file" loading={uploading} onClick={() => input.current?.click()}>
                Upload documents
              </Button>
            ) : undefined
          }
        />
      )}
      <div className="space-y-3">
        {docs?.map((d) => {
          const s = STATUS[d.status];
          return (
            <div
              key={d.id}
              className="border border-outline-variant bg-surface-container-lowest transition-shadow hover:shadow-card"
            >
              <div className="flex flex-wrap items-center gap-4 p-4">
                <span
                  aria-hidden
                  className="flex h-12 w-10 shrink-0 flex-col items-center justify-end bg-primary-fixed pb-1.5 text-[10px] font-extrabold tracking-wide text-primary [clip-path:polygon(0_0,70%_0,100%_22%,100%_100%,0_100%)]"
                >
                  {kind(d.filename)}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <h3 className="truncate font-bold text-primary">{d.filename}</h3>
                    <span title={s.hint}>
                      <Chip tone={s.tone} icon={s.icon}>
                        {s.label}
                      </Chip>
                    </span>
                  </div>
                  <p className="text-sm text-on-surface-variant">
                    {size(d.size_bytes)} · {new Date(d.created_at).toLocaleDateString("en")} ·{" "}
                    {s.hint}
                  </p>
                </div>
                {canWrite &&
                  (confirmDoc === d.id ? (
                    <div className="flex gap-2">
                      <Button
                        variant="danger"
                        aria-label={`Confirm delete ${d.filename}`}
                        onClick={() => {
                          setConfirmDoc(null);
                          void remove({ documentId: d.id });
                        }}
                      >
                        Confirm delete
                      </Button>
                      <Button variant="secondary" onClick={() => setConfirmDoc(null)}>
                        Cancel
                      </Button>
                    </div>
                  ) : (
                    <Button
                      variant="secondary"
                      icon="delete"
                      aria-label={`Delete ${d.filename}`}
                      disabled={d.status === "deleting"}
                      onClick={() => setConfirmDoc(d.id)}
                    >
                      Delete
                    </Button>
                  ))}
              </div>
              {d.status === "indexed" && <SplitReport doc={d} />}
              {d.error && (
                <div className="px-4 pb-4">
                  <Notice tone="error">{d.error}</Notice>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
