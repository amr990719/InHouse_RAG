"use client";

import { useState } from "react";
import { useOrgGroups } from "@/lib/tenant";
import { DocumentList } from "@/components/library/DocumentList";
import { GroupList } from "@/components/library/GroupList";
import { EmptyState, Notice, PageHeader, Skeleton } from "@/components/ui";

export default function LibraryPage() {
  const { data: groups, isLoading, isError } = useOrgGroups();
  // /library?group=<id> (from the chat reindex link) opens that group
  const [chosen, setChosen] = useState<string | null>(() =>
    typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("group"),
  );
  const selected = groups?.find((g) => g.id === chosen) ?? groups?.[0] ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Knowledge base"
        title="Library"
        description="Your note groups and every document in them. Chat answers come only from these files."
      />
      {isError && <Notice tone="error">Could not load your library.</Notice>}
      {isLoading && (
        <div className="grid gap-6 md:grid-cols-[280px_1fr]" aria-label="Loading">
          <div className="space-y-3">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
          <Skeleton className="h-64 w-full" />
        </div>
      )}
      {groups && (
        <div className="grid gap-6 md:grid-cols-[280px_1fr]">
          <GroupList groups={groups} selectedId={selected?.id ?? null} onSelect={setChosen} />
          {selected ? (
            <DocumentList
              key={selected.id}
              group={selected}
              onGroupDeleted={() => setChosen(null)}
            />
          ) : (
            <EmptyState
              icon="folder_open"
              title="No note groups yet"
              text="Create a group to start adding documents."
            />
          )}
        </div>
      )}
    </div>
  );
}
