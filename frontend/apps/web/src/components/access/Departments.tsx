"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  useCreateDepartmentMutation,
  useDeleteDepartmentMutation,
  useListDepartmentsQuery,
  useListMembersQuery,
  useUpdateDepartmentMutation,
  type DepartmentOut,
} from "@inhouse/api-client";
import { Section, SectionSkeleton } from "../settings/bits";
import { Button, Dialog, Notice, TextField } from "../ui";
import { PickList } from "./PickList";

export function Departments({ orgId }: { orgId: string }) {
  const { data: departments, isError } = useListDepartmentsQuery({ orgId });
  const { data: members = [] } = useListMembersQuery({ orgId });
  const [create, { isLoading }] = useCreateDepartmentMutation();
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<DepartmentOut | null>(null);
  const email = new Map(members.map((m) => [m.user_id, m.email]));

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const name = String(new FormData(form).get("name")).trim();
    if (!name) return;
    const r = await create({ orgId, departmentIn: { name } });
    setError("error" in r ? errorMessage(r.error) : null);
    if (!("error" in r)) form.reset();
  }

  if (isError) return <Notice tone="error">Could not load the departments.</Notice>;
  if (!departments) return <SectionSkeleton />;
  return (
    <Section title="Departments">
      <p className="text-sm text-on-surface-variant">
        Give a folder to a department, and everyone in it can read the folder and ask about it.
      </p>
      <form method="post" onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <div className="min-w-60 flex-1">
          <TextField
            id="department-name"
            name="name"
            label="New department"
            placeholder="e.g. Finance"
            maxLength={80}
            required
          />
        </div>
        <Button type="submit" icon="add" loading={isLoading}>
          Add
        </Button>
      </form>
      {error && <Notice tone="error">{error}</Notice>}
      {departments.length > 0 && (
        <div className="divide-y divide-outline-variant border border-outline-variant bg-surface-container-lowest">
          {departments.map((d) => (
            <div key={d.id} className="flex flex-wrap items-center gap-3 p-3">
              <div className="min-w-0 flex-1">
                <p className="font-bold text-primary">{d.name}</p>
                <p className="truncate text-sm text-on-surface-variant">
                  {d.member_ids.length === 0
                    ? "Nobody yet"
                    : d.member_ids.map((id) => email.get(id) ?? "?").join(", ")}
                </p>
              </div>
              <Button compact variant="secondary" icon="group" onClick={() => setEditing(d)}>
                Edit
              </Button>
            </div>
          ))}
        </div>
      )}
      {editing && (
        <EditDepartment
          orgId={orgId}
          department={editing}
          people={members
            .filter((m) => m.role === "member")
            .map((m) => ({ id: m.user_id, label: m.email }))}
          onClose={() => setEditing(null)}
        />
      )}
    </Section>
  );
}

function EditDepartment({
  orgId,
  department,
  people,
  onClose,
}: {
  orgId: string;
  department: DepartmentOut;
  people: { id: string; label: string }[];
  onClose: () => void;
}) {
  const [update, { isLoading }] = useUpdateDepartmentMutation();
  const [remove, { isLoading: removing }] = useDeleteDepartmentMutation();
  const [name, setName] = useState(department.name);
  const [chosen, setChosen] = useState(department.member_ids);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const target = { orgId, departmentId: department.id };

  async function save() {
    const r = await update({
      ...target,
      departmentUpdate: { name: name.trim(), member_ids: chosen },
    });
    if ("error" in r) setError(errorMessage(r.error));
    else onClose();
  }

  return (
    <Dialog
      title={department.name}
      onClose={onClose}
      footer={
        confirming ? (
          <>
            <Button variant="secondary" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={removing}
              onClick={async () => {
                const r = await remove(target);
                if ("error" in r) setError(errorMessage(r.error));
                else onClose();
              }}
            >
              Confirm delete
            </Button>
          </>
        ) : (
          <>
            <Button variant="secondary" icon="delete" onClick={() => setConfirming(true)}>
              Delete
            </Button>
            <Button loading={isLoading} disabled={!name.trim()} onClick={() => void save()}>
              Save
            </Button>
          </>
        )
      }
    >
      <TextField
        id="department-rename"
        label="Name"
        value={name}
        maxLength={80}
        onChange={(e) => setName(e.target.value)}
      />
      <PickList
        id="department-people"
        label="People"
        options={people}
        selected={chosen}
        onChange={setChosen}
        empty="Add people under Settings > Members first."
      />
      {confirming && (
        <Notice tone="error">
          Its people lose the folders they could read only through this department. No folder or
          document is deleted.
        </Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </Dialog>
  );
}
