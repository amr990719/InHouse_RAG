"use client";

import { use, useState } from "react";
import { useRouter } from "next/navigation";
import {
  errorMessage,
  useAddAdminMutation,
  useRemoveAdminMutation,
  useAuditQuery,
  useGetTenantQuery,
  useGetPricingQuery,
  useListPaymentsQuery,
  useOffboardMutation,
  useRecordPaymentMutation,
  useResumeMutation,
  useSetPlanMutation,
  useSuspendMutation,
} from "@inhouse/api-client";
import { Button, EmptyState, Notice, SelectField, TextField } from "@/components/ui";
import { Dialog, Meter, Skeleton, StatusChip, pageTitle } from "@/components/admin/parts";

export default function TenantPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { data: t, isLoading, isError, refetch } = useGetTenantQuery({ tenantId: id });
  const { data: pricing } = useGetPricingQuery();
  const { data: audit } = useAuditQuery({ tenantId: id, limit: 50 });
  const { data: payments } = useListPaymentsQuery({ tenantId: id });
  const [record, { isLoading: recording }] = useRecordPaymentMutation();
  const [setPlan, { isLoading: savingPlan }] = useSetPlanMutation();
  const [suspend, { isLoading: suspending }] = useSuspendMutation();
  const [resume, { isLoading: resuming }] = useResumeMutation();
  const [addAdmin, { isLoading: addingAdmin }] = useAddAdminMutation();
  const [removeAdmin] = useRemoveAdminMutation();
  // The API returns admin emails only; ids are known for admins added in this session.
  const [offboard, { isLoading: offboarding }] = useOffboardMutation();
  const [dialog, setDialog] = useState<"suspend" | "offboard" | "payment" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");

  async function run(p: PromiseLike<{ error?: unknown }>, done?: () => void) {
    setError(null);
    const r = await p;
    if (r.error) setError(errorMessage(r.error));
    else {
      setDialog(null);
      done?.();
    }
  }

  if (isLoading) return <Skeleton className="h-64 w-full" />;
  if (isError || !t)
    return (
      <Notice tone="error">
        Could not load this company.{" "}
        <button className="underline" onClick={() => void refetch()}>
          Retry
        </button>
      </Notice>
    );

  const limits = {
    members: t.seats,
    documents: pricing && t.doc_packs !== null ? t.doc_packs * pricing.doc_pack_size : null,
  };
  const paidUntil = payments
    ?.map((x) => x.period_end)
    .sort()
    .at(-1);
  const daysLeft = paidUntil
    ? Math.max(0, Math.ceil((new Date(paidUntil).getTime() - Date.now()) / 86_400_000))
    : null;
  const today = new Date();
  const nextMonth = new Date(today);
  nextMonth.setMonth(nextMonth.getMonth() + 1);
  const day = (d: Date) => d.toISOString().slice(0, 10);
  const money = (c: number, cur: string) =>
    new Intl.NumberFormat("en", { style: "currency", currency: cur.toUpperCase() }).format(c / 100);
  const suspended = t.status === "suspended";
  const card = "space-y-4 border border-outline-variant bg-surface p-6";

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className={pageTitle}>{t.name}</h1>
        <StatusChip value={t.status} />
        <StatusChip value={t.subscription_status} />
      </div>
      <p className="text-sm text-on-surface-variant">
        Operators see account data only, never documents or chats.
      </p>
      {error && <Notice tone="error">{error}</Notice>}

      <section className={card}>
        <h2 className="font-headline text-xl font-bold text-primary">Admins</h2>
        <ul className="divide-y divide-outline-variant text-sm">
          {t.admin_emails.map((email, i) => (
            <li key={email} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>{email}</span>
              {t.admin_ids[i] && (
                <Button
                  variant="secondary"
                  icon="person_remove"
                  onClick={() => {
                    if (!window.confirm(`Remove ${email} as admin?`)) return;
                    void run(removeAdmin({ tenantId: id, userId: t.admin_ids[i] ?? "" }));
                  }}
                >
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
        <form
          method="post"
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const email = String(new FormData(form).get("email")).trim();
            void (async () => {
              setError(null);
              const r = await addAdmin({ tenantId: id, adminIn: { email } });
              if ("error" in r) setError(errorMessage(r.error));
              else {
                form.reset();
              }
            })();
          }}
        >
          <TextField id="admin_email" name="email" type="email" label="Add admin" required />
          <Button type="submit" icon="person_add" loading={addingAdmin}>
            Add admin
          </Button>
        </form>
        <p className="text-xs text-on-surface-variant">
          An admin without an account receives an invite email. The last admin cannot be removed.
        </p>
      </section>

      <section className={card}>
        <h2 className="font-headline text-xl font-bold text-primary">
          Users, documents and billing (manual)
        </h2>
        <form
          method="post"
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const status = String(f.get("status"));
            void run(
              setPlan({
                tenantId: id,
                planIn: {
                  seats: Number(f.get("seats")) || null,
                  doc_packs: Number(f.get("doc_packs")) || null,
                  status: status ? (status as "active" | "incomplete" | "canceled") : null,
                },
              }),
            );
          }}
        >
          <TextField
            id="seats"
            name="seats"
            type="number"
            label="Users"
            min={pricing?.min_seats}
            max={pricing?.max_seats}
            defaultValue={t.seats ?? ""}
          />
          <TextField
            id="doc_packs"
            name="doc_packs"
            type="number"
            label="Document packs"
            min={pricing?.min_doc_packs}
            max={pricing?.max_doc_packs}
            defaultValue={t.doc_packs ?? ""}
          />
          <SelectField
            id="status"
            name="status"
            label="Subscription status"
            defaultValue=""
            options={[
              { value: "", label: "Keep current" },
              { value: "active", label: "Active" },
              { value: "incomplete", label: "Incomplete" },
              { value: "canceled", label: "Canceled" },
            ]}
          />
          <Button type="submit" loading={savingPlan}>
            Save
          </Button>
        </form>
      </section>

      <section className={card}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-headline text-xl font-bold text-primary">Payments</h2>
          <Button icon="add" onClick={() => setDialog("payment")}>
            Record payment
          </Button>
        </div>
        {paidUntil && (
          <p className="text-sm">
            Paid until <b>{new Date(paidUntil).toLocaleDateString()}</b> ({daysLeft} days left)
          </p>
        )}
        {payments && payments.length === 0 && (
          <EmptyState
            icon="receipt_long"
            title="No payments"
            text="Nothing has been recorded yet."
          />
        )}
        {!!payments?.length && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs tracking-widest text-on-surface-variant uppercase">
                <tr>
                  {["Receipt no", "Amount", "Period", "Paid", "By", "Note"].map((h) => (
                    <th key={h} className="py-2 pr-4">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {payments.map((x) => (
                  <tr key={x.id}>
                    <td className="py-2 pr-4 font-semibold">{x.receipt_no}</td>
                    <td className="pr-4">{money(x.amount_cents, x.currency)}</td>
                    <td className="pr-4">
                      {new Date(x.period_start).toLocaleDateString()} to{" "}
                      {new Date(x.period_end).toLocaleDateString()}
                    </td>
                    <td className="pr-4">{new Date(x.paid_at).toLocaleDateString()}</td>
                    <td className="pr-4">{x.recorded_by.slice(0, 8)}</td>
                    <td>{x.note ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className={card}>
        <h2 className="font-headline text-xl font-bold text-primary">Usage</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Meter label="Members" used={t.member_count} max={limits.members} />
          <Meter label="Documents" used={t.document_count} max={limits.documents} />
        </div>
        <p className="text-sm text-on-surface-variant">
          Data source: {t.data_source_kind ?? "platform"}{" "}
          <StatusChip value={t.data_source_status ?? "ok"} /> · Egress policy: {t.egress_policy}
        </p>
      </section>

      <section className={card}>
        <h2 className="font-headline text-xl font-bold text-primary">Danger zone</h2>
        <div className="flex flex-wrap gap-3">
          {suspended ? (
            <Button
              variant="secondary"
              loading={resuming}
              onClick={() => void run(resume({ tenantId: id }))}
            >
              Reactivate
            </Button>
          ) : (
            <Button variant="secondary" onClick={() => setDialog("suspend")}>
              Suspend
            </Button>
          )}
          <Button variant="danger" onClick={() => setDialog("offboard")}>
            Offboard
          </Button>
        </div>
      </section>

      <section className={card}>
        <h2 className="font-headline text-xl font-bold text-primary">Audit</h2>
        {audit && audit.length === 0 && (
          <EmptyState icon="history" title="No entries" text="Nothing has been recorded yet." />
        )}
        <ul className="divide-y divide-outline-variant text-sm">
          {audit?.map((a) => (
            <li key={a.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span className="font-bold">{a.action}</span>
              <span className="text-on-surface-variant">
                {a.actor_id.slice(0, 8)} · {new Date(a.created_at).toLocaleString()}
              </span>
            </li>
          ))}
        </ul>
      </section>

      {dialog === "payment" && (
        <Dialog title="Record payment" onClose={() => setDialog(null)}>
          <form
            method="post"
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const num = (k: string) => Number(f.get(k)) || null;
              const note = String(f.get("note")).trim();
              void run(
                record({
                  tenantId: id,
                  paymentIn: {
                    amount_cents: Math.round(Number(f.get("amount")) * 100),
                    receipt_no: String(f.get("receipt_no")).trim(),
                    period_start: `${String(f.get("period_start"))}T00:00:00Z`,
                    period_end: `${String(f.get("period_end"))}T00:00:00Z`,
                    seats: num("seats"),
                    doc_packs: num("doc_packs"),
                    note: note || null,
                  },
                }),
              );
            }}
          >
            <TextField
              id="amount"
              name="amount"
              type="number"
              step="0.01"
              min="0"
              label="Amount"
              required
            />
            <TextField id="receipt_no" name="receipt_no" label="Receipt no" required />
            <div className="grid grid-cols-2 gap-3">
              <TextField
                id="period_start"
                name="period_start"
                type="date"
                label="Period start"
                defaultValue={day(today)}
                required
              />
              <TextField
                id="period_end"
                name="period_end"
                type="date"
                label="Period end"
                defaultValue={day(nextMonth)}
                required
              />
              <TextField
                id="p_seats"
                name="seats"
                type="number"
                label="Users (optional)"
                min={pricing?.min_seats}
                max={pricing?.max_seats}
                hint={`Now ${t.seats ?? "-"}`}
              />
              <TextField
                id="p_packs"
                name="doc_packs"
                type="number"
                label="Document packs (optional)"
                min={pricing?.min_doc_packs}
                max={pricing?.max_doc_packs}
                hint={`Now ${t.doc_packs ?? "-"}`}
              />
            </div>
            <TextField id="note" name="note" label="Note (internal)" />
            <Button type="submit" loading={recording}>
              Record payment
            </Button>
          </form>
        </Dialog>
      )}
      {dialog === "suspend" && (
        <Dialog title="Suspend company" onClose={() => setDialog(null)}>
          <form
            method="post"
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              const reason = String(new FormData(e.currentTarget).get("reason")).trim();
              void run(suspend({ tenantId: id, body: { reason: reason || null } }));
            }}
          >
            <p className="text-sm text-on-surface-variant">
              Members lose access until you reactivate the company. The reason is written to the
              audit log.
            </p>
            <TextField id="reason" name="reason" label="Reason" required />
            <Button type="submit" loading={suspending}>
              Suspend
            </Button>
          </form>
        </Dialog>
      )}
      {dialog === "offboard" && (
        <Dialog title="Offboard company" onClose={() => setDialog(null)}>
          <Notice tone="error">
            This deletes the company&apos;s vectors, files and chats. It cannot be undone.
          </Notice>
          <TextField
            id="confirm"
            label={`Type "${t.name}" to confirm`}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            autoComplete="off"
          />
          <Button
            variant="danger"
            disabled={typed !== t.name}
            loading={offboarding}
            onClick={() =>
              void run(offboard({ tenantId: id }), () => router.push("/admin/tenants"))
            }
          >
            Offboard permanently
          </Button>
        </Dialog>
      )}
    </>
  );
}
