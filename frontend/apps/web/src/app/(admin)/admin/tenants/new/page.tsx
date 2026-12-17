"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { errorMessage, useCreateTenantMutation, type TenantOut } from "@inhouse/api-client";
import { Button, Notice, TextField } from "@/components/ui";
import { PriceCalculator } from "@/components/pricing/PriceCalculator";
import { StatusChip, pageTitle } from "@/components/admin/parts";

export default function NewTenantPage() {
  const [create, { isLoading }] = useCreateTenantMutation();
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<TenantOut | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    const r = await create({
      tenantCreate: {
        name: String(f.get("name")).trim(),
        owner_email: String(f.get("owner_email")).trim(),
        seats: Number(f.get("seats")),
        doc_packs: Number(f.get("doc_packs")),
        activate: f.get("activate") === "on",
        member_emails: String(f.get("member_emails"))
          .split(/[\s,;]+/)
          .filter(Boolean),
      },
    });
    if ("error" in r) setError(errorMessage(r.error));
    else setCreated(r.data);
  }

  if (created)
    return (
      <div className="max-w-xl space-y-4 border border-outline-variant bg-surface p-6">
        <Notice tone="success">
          Company created. Invite emails were sent to the admin and the users, and the company's
          vector collection is ready.
        </Notice>
        <p className="font-headline text-xl font-bold text-primary">{created.name}</p>
        <p className="text-sm text-on-surface-variant">
          {created.admin_emails.join(", ")} · {created.seats} users, {created.doc_packs} document
          packs · <StatusChip value={created.subscription_status} />
        </p>
        <Link href={`/admin/tenants/${created.id}`} className="font-bold text-primary underline">
          Open company
        </Link>
      </div>
    );

  return (
    <>
      <h1 className={pageTitle}>New company</h1>
      <form
        method="post"
        onSubmit={submit}
        className="max-w-3xl space-y-4 border border-outline-variant bg-surface p-6"
      >
        <TextField id="name" name="name" label="Company name" required />
        <TextField
          id="owner_email"
          name="owner_email"
          type="email"
          label="Company admin email"
          required
        />
        <label htmlFor="member_emails" className="block text-sm font-semibold">
          User emails (optional, one per line)
          <textarea
            id="member_emails"
            name="member_emails"
            rows={4}
            autoComplete="off"
            className="mt-1 block w-full border border-outline-variant bg-surface p-2 font-normal"
          />
        </label>
        <PriceCalculator />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="activate" /> Activate now (manual billing)
        </label>
        <p className="text-sm text-on-surface-variant">
          The admin and the users count against the seats. Each one receives an invite email to set a password and sign in. Without
          activation the company starts on a 14 day trial.
        </p>
        {error && <Notice tone="error">{error}</Notice>}
        <Button type="submit" icon="add" loading={isLoading}>
          Create company
        </Button>
      </form>
    </>
  );
}
