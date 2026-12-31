"use client";

import Link from "next/link";
import { useState } from "react";
import {
  errorMessage,
  useListDepartmentsQuery,
  useListFolderAccessQuery,
  useListMembersQuery,
  useSetFolderAccessMutation,
  type FolderAccessOut,
} from "@inhouse/api-client";
import { Section, SectionSkeleton } from "../settings/bits";
import { Button, Chip, Dialog, Notice } from "../ui";
import { PickList } from "./PickList";

export function FolderAccess({ orgId }: { orgId: string }) {
  const { data, isError } = useListFolderAccessQuery({ orgId });
  const { data: departments = [] } = useListDepartmentsQuery({ orgId });
  const { data: members = [] } = useListMembersQuery({ orgId });
  const [editing, setEditing] = useState<FolderAccessOut | null>(null);

  if (isError) return <Notice tone="error">Could not load the folders.</Notice>;
  if (!data) return <SectionSkeleton />;
  const departmentName = new Map(departments.map((d) => [d.id, d.name]));
  const email = new Map(members.map((m) => [m.user_id, m.email]));
  return (
    <Section title="Folders">
      <p className="text-sm text-on-surface-variant">
        A new folder is closed: only admins see it until you give access. People who cannot read a
        folder do not see that it exists, and the chat never uses it for them.
      </p>
      {data.folders.length === 0 && (
        <p className="text-sm">
          No folders yet.{" "}
          <Link href="/library" className="font-semibold text-primary underline">
            Create one in the library
          </Link>
        </p>
      )}
      {data.folders.length > 0 && (
        <div className="divide-y divide-outline-variant border border-outline-variant bg-surface-container-lowest">
          {data.folders.map((f) => (
            <div key={f.group_id} className="flex flex-wrap items-center gap-3 p-3">
              <div className="min-w-0 flex-1 space-y-1.5">
                <p className="font-bold text-primary">
                  {f.name}{" "}
                  <span className="text-sm font-normal text-on-surface-variant">
                    {f.documents} {f.documents === 1 ? "document" : "documents"}
                  </span>
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {f.visibility === "company" ? (
                    <Chip tone="success" icon="domain">
                      Whole company
                    </Chip>
                  ) : (
                    <>
                      {f.department_ids.map((id) => (
                        <Chip key={id} tone="primary" icon="group">
                          {departmentName.get(id) ?? "?"}
                        </Chip>
                      ))}
                      {f.user_ids.map((id) => (
                        <Chip key={id} icon="person">
                          {email.get(id) ?? "?"}
                        </Chip>
                      ))}
                      {f.department_ids.length + f.user_ids.length === 0 && (
                        <Chip tone="warning" icon="lock">
                          Admins only
                        </Chip>
                      )}
                    </>
                  )}
                </div>
              </div>
              <Button compact variant="secondary" icon="key" onClick={() => setEditing(f)}>
                Change access
              </Button>
            </div>
          ))}
        </div>
      )}
      {data.private.folders > 0 && (
        <p className="text-sm text-on-surface-variant">
          People also keep {data.private.folders} private{" "}
          {data.private.folders === 1 ? "folder" : "folders"} with {data.private.documents}{" "}
          {data.private.documents === 1 ? "document" : "documents"} of their own. Only the owner can
          see them.
        </p>
      )}
      {editing && (
        <EditAccess
          orgId={orgId}
          folder={editing}
          departments={departments.map((d) => ({
            id: d.id,
            label: `${d.name} (${d.member_ids.length})`,
          }))}
          people={members
            .filter((m) => m.role === "member")
            .map((m) => ({ id: m.user_id, label: m.email }))}
          onClose={() => setEditing(null)}
        />
      )}
    </Section>
  );
}

function EditAccess({
  orgId,
  folder,
  departments,
  people,
  onClose,
}: {
  orgId: string;
  folder: FolderAccessOut;
  departments: { id: string; label: string }[];
  people: { id: string; label: string }[];
  onClose: () => void;
}) {
  const [save, { isLoading }] = useSetFolderAccessMutation();
  const [visibility, setVisibility] = useState(folder.visibility);
  const [departmentIds, setDepartmentIds] = useState(folder.department_ids);
  const [userIds, setUserIds] = useState(folder.user_ids);
  const [error, setError] = useState<string | null>(null);
  const restricted = visibility === "restricted";

  async function submit() {
    const r = await save({
      orgId,
      groupId: folder.group_id,
      folderAccessIn: {
        visibility,
        department_ids: restricted ? departmentIds : [],
        user_ids: restricted ? userIds : [],
      },
    });
    if ("error" in r) setError(errorMessage(r.error));
    else onClose();
  }

  return (
    <Dialog
      title={`Who can read ${folder.name}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={isLoading} onClick={() => void submit()}>
            Save
          </Button>
        </>
      }
    >
      <fieldset className="space-y-2">
        <legend className="sr-only">Who can read it</legend>
        {(
          [
            ["restricted", "Only the departments and people chosen below"],
            ["company", "Everyone in the company"],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex cursor-pointer items-center gap-2.5">
            <input
              type="radio"
              name="visibility"
              checked={visibility === value}
              onChange={() => setVisibility(value)}
            />
            {label}
          </label>
        ))}
      </fieldset>
      {restricted && (
        <>
          <PickList
            id="folder-departments"
            label="Departments"
            options={departments}
            selected={departmentIds}
            onChange={setDepartmentIds}
            empty="No departments yet."
          />
          <PickList
            id="folder-people"
            label="People"
            options={people}
            selected={userIds}
            onChange={setUserIds}
            empty="Add people under Settings > Members first."
          />
        </>
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </Dialog>
  );
}
