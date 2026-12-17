"use client";

import Link from "next/link";
import { useState } from "react";
import {
  errorMessage,
  useAdminHandleRequestMutation,
  useAdminListRequestsQuery,
  useGetQuoteQuery,
  useListTenantsQuery,
  type RequestOut,
} from "@inhouse/api-client";
import { Button, EmptyState, Notice } from "@/components/ui";
import { Skeleton, StatusChip, pageTitle } from "@/components/admin/parts";
import { formatMoney } from "@/components/settings/bits";

function Estimate({ seats, packs }: { seats: number; packs: number }) {
  const { data } = useGetQuoteQuery({ seats, docPacks: packs });
  return <>{data ? formatMoney(data.monthly_total_cents, data.currency) : "..."}</>;
}

export default function RequestsPage() {
  const [status, setStatus] = useState<"new" | "handled" | "">("new");
  const { data, isLoading, isError, refetch } = useAdminListRequestsQuery({
    status: status || null,
  });
  const tenants = useListTenantsQuery().data;
  const [handle, { isLoading: handling }] = useAdminHandleRequestMutation();
  const [error, setError] = useState<string | null>(null);
  const name = (r: RequestOut) => tenants?.find((t) => t.id === r.tenant_id)?.name ?? r.tenant_id;

  async function done(id: string) {
    setError(null);
    const r = await handle({ requestId: id });
    if (r.error) setError(errorMessage(r.error));
  }

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className={pageTitle}>Subscription requests</h1>
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value as "new" | "handled" | "")}
          className="border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm"
        >
          <option value="new">New</option>
          <option value="handled">Handled</option>
          <option value="">All</option>
        </select>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {isError && (
        <Notice tone="error">
          Could not load requests.{" "}
          <button className="underline" onClick={() => void refetch()}>
            Retry
          </button>
        </Notice>
      )}
      {isLoading && <Skeleton className="h-24 w-full" />}
      {data && data.length === 0 && (
        <EmptyState icon="inbox" title="No requests" text="Nothing matches this filter." />
      )}
      {!!data?.length && (
        <div className="overflow-x-auto border border-outline-variant bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b-2 border-outline-variant text-xs tracking-widest text-on-surface-variant uppercase">
              <tr>
                {[
                  "Company",
                  "Users",
                  "Document packs",
                  "Estimate / month",
                  "Message",
                  "Status",
                  "",
                ].map((h) => (
                  <th key={h} className="px-4 py-3">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className="border-b border-outline-variant last:border-0">
                  <td className="px-4 py-3 font-bold text-primary">
                    <Link href={`/admin/tenants/${r.tenant_id}`} className="hover:underline">
                      {name(r)}
                    </Link>
                    <div className="text-xs font-normal text-on-surface-variant">
                      {new Date(r.created_at).toLocaleDateString()}
                    </div>
                  </td>
                  <td className="px-4 py-3">{r.seats}</td>
                  <td className="px-4 py-3">{r.doc_packs}</td>
                  <td className="px-4 py-3">
                    <Estimate seats={r.seats} packs={r.doc_packs} />
                  </td>
                  <td className="max-w-xs px-4 py-3">{r.message ?? "-"}</td>
                  <td className="px-4 py-3">
                    <StatusChip value={r.status} />
                  </td>
                  <td className="space-x-2 px-4 py-3 whitespace-nowrap">
                    <Link
                      href={`/admin/tenants/${r.tenant_id}`}
                      className="font-semibold text-primary underline"
                    >
                      Record payment
                    </Link>
                    {r.status === "new" && (
                      <Button
                        variant="secondary"
                        compact
                        loading={handling}
                        onClick={() => void done(r.id)}
                      >
                        Mark handled
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
