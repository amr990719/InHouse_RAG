"use client";

import {
  errorMessage,
  useGetPlanQuery,
  useGetPricingQuery,
  useListRequestsQuery,
  usePaymentsQuery,
  useWorkspace,
} from "@inhouse/api-client";
import { Chip, EmptyState, Notice } from "@/components/ui";
import { PriceCalculator } from "@/components/pricing/PriceCalculator";
import { RequestForm } from "@/components/pricing/RequestForm";
import {
  Section,
  SectionSkeleton,
  StatusChip,
  formatDate,
  formatMoney,
  statusInfo,
} from "@/components/settings/bits";
import { UsageMeters } from "@/components/settings/UsageMeters";
import { CONTACT_EMAIL } from "@/lib/config";

const th = "py-2 pr-4";

export default function BillingPage() {
  const { org } = useWorkspace();
  const arg = { orgId: org?.id ?? "" };
  const plan = useGetPlanQuery(arg, { skip: !org });
  const payments = usePaymentsQuery(arg, { skip: !org });
  const requests = useListRequestsQuery(arg, { skip: !org });
  const currency = useGetPricingQuery().data?.currency ?? "usd";

  if (plan.error) return <Notice tone="error">{errorMessage(plan.error)}</Notice>;
  if (plan.isLoading || !plan.data) return <SectionSkeleton />;
  const p = plan.data;
  const why =
    p.status === "past_due"
      ? p.writable
        ? "Payment period ended: renew soon to keep full access. Contact us."
        : "Payment period ended: the workspace is read-only until you renew. Contact us."
      : statusInfo(p.status).why;
  const canRequest = org?.role === "admin";

  return (
    <div className="space-y-6">
      <Section title="Subscription" aside={<StatusChip status={p.status} />}>
        <p className="border border-outline-variant bg-surface-container px-3 py-2 text-sm">
          Questions about payment or your plan? Write to{" "}
          <a className="font-bold text-primary underline" href={`mailto:${CONTACT_EMAIL}`}>
            {CONTACT_EMAIL}
          </a>
          . You pay against a receipt; we record it and activate your workspace.
        </p>
        {p.seats !== null && p.doc_packs !== null && (
          <p className="text-lg font-bold">
            {p.seats} users, {p.doc_packs} document {p.doc_packs === 1 ? "pack" : "packs"} · about{" "}
            {formatMoney(p.monthly_total_cents, currency)} / month (estimate)
          </p>
        )}
        <p className="text-sm text-on-surface-variant">{why}</p>
        {p.blocker && <Notice tone="error">{p.blocker}</Notice>}
        {p.status === "active" && p.current_period_end && (
          <p className="text-sm">
            Paid until <b>{formatDate(p.current_period_end)}</b>
            {p.days_left !== null && <> ({p.days_left} days left)</>}
          </p>
        )}
        {p.status === "past_due" && p.current_period_end && (
          <p className="text-sm">
            Period ended on <b>{formatDate(p.current_period_end)}</b>
          </p>
        )}
      </Section>

      <Section title="Usage">
        <UsageMeters plan={p} />
      </Section>

      <Section title="Payment history">
        {payments.isLoading && <SectionSkeleton />}
        {payments.isError && <Notice tone="error">Could not load payments.</Notice>}
        {payments.data?.length === 0 && (
          <EmptyState
            icon="receipt_long"
            title="No payments yet"
            text="Payments appear here once we have recorded them."
          />
        )}
        {!!payments.data?.length && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs tracking-widest text-on-surface-variant uppercase">
                <tr>
                  <th className={th}>Receipt no</th>
                  <th className={th}>Amount</th>
                  <th className={th}>Paid period</th>
                  <th className={th}>Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {payments.data.map((x) => (
                  <tr key={x.id}>
                    <td className="py-2 pr-4 font-semibold">{x.receipt_no}</td>
                    <td className="pr-4">{formatMoney(x.amount_cents, x.currency)}</td>
                    <td className="pr-4">
                      {formatDate(x.period_start)} to {formatDate(x.period_end)}
                    </td>
                    <td className="pr-4">{formatDate(x.paid_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section title="Request more users or documents">
        {canRequest ? (
          <PriceCalculator
            initial={{ seats: p.seats ?? undefined, docPacks: p.doc_packs ?? undefined }}
            used={p.used}
            action={({ seats, docPacks }) =>
              org && (
                <RequestForm
                  orgId={org.id}
                  seats={seats}
                  docPacks={docPacks}
                  label="Send request"
                />
              )
            }
          />
        ) : (
          <p className="text-sm text-on-surface-variant">Ask your workspace admin.</p>
        )}
        {!!requests.data?.length && (
          <ul className="divide-y divide-outline-variant text-sm">
            {requests.data.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  {r.seats} users, {r.doc_packs} document {r.doc_packs === 1 ? "pack" : "packs"} ·{" "}
                  {formatDate(r.created_at)}
                  {r.message && <span className="text-on-surface-variant"> · {r.message}</span>}
                </span>
                <Chip tone={r.status === "handled" ? "success" : "neutral"}>{r.status}</Chip>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}
