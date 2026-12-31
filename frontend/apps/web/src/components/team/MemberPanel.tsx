"use client";

import { useState, type FormEvent } from "react";
import {
  errorMessage,
  useAddMemberMutation,
  useListMembersQuery,
  useRemoveMemberMutation,
} from "@inhouse/api-client";
import { useLimitHandler } from "@/lib/tenant";
import { Button, Chip, Notice, TextField } from "../ui";

export function MemberPanel({ orgId }: { orgId: string }) {
  const { data: members } = useListMembersQuery({ orgId });
  const [add, { isLoading: adding }] = useAddMemberMutation();
  const [remove] = useRemoveMemberMutation();
  const [error, setError] = useState<string | null>(null);
  const limit = useLimitHandler();

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setError(null);
    const r = await add({
      orgId,
      memberIn: { email: String(new FormData(form).get("email")).trim() },
    });
    if ("error" in r) {
      if (!limit(r.error)) setError(errorMessage(r.error));
    } else form.reset();
  }

  async function removeUser(memberId: string) {
    setError(null);
    const r = await remove({ orgId, memberId });
    if ("error" in r) setError(errorMessage(r.error));
  }

  return (
    <div className="space-y-3">
      <form method="post" onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <div className="min-w-60 flex-1">
          <TextField
            id={`email-${orgId}`}
            name="email"
            type="email"
            label="Add user by email"
            required
          />
        </div>
        <Button type="submit" icon="person_add" loading={adding}>
          Add
        </Button>
      </form>
      <p className="text-xs text-on-surface-variant">
        Users added here are normal users; company admins are set up by us. The person must have
        signed up already. They can chat over folders open to the whole company, folders you give
        them under Access, and their own private folders.
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="divide-y divide-outline-variant border border-outline-variant">
        {members?.map((m) => (
          <div key={m.user_id} className="flex flex-wrap items-center gap-3 p-3">
            <span className="min-w-0 flex-1 truncate text-sm">{m.email}</span>
            {m.role === "admin" ? (
              <Chip tone="primary">Admin</Chip>
            ) : (
              <Button
                variant="secondary"
                icon="person_remove"
                onClick={() => void removeUser(m.user_id)}
              >
                Remove
              </Button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
