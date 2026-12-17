"use client";

import Link from "next/link";
import { Suspense } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useAdminListRequestsQuery, useListTenantsQuery } from "@inhouse/api-client";
import { Button, Chip, EmptyState, Notice } from "@/components/ui";
import { Skeleton, StatusChip, pageTitle } from "@/components/admin/parts";

function Tenants() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const { data, isLoading, isError, refetch } = useListTenantsQuery();
  const newRequests = useAdminListRequestsQuery({ status: "new" }).data;
  const q = params.get("q") ?? "";
  const status = params.get("status") ?? "";

  function set(key: string, value: string) {
    const p = new URLSearchParams(params.toString());
    if (value) p.set(key, value);
    else p.delete(key);
    router.replace(`${path}?${p.toString()}`);
  }

  const companies = data ?? [];
  const rows = companies.filter(
    (t) =>
      (!q || `${t.name} ${t.admin_emails.join(" ")}`.toLowerCase().includes(q.toLowerCase())) &&
      (!status || t.subscription_status === status || t.status === status),
  );
  const field = "border border-outline-variant bg-surface-container-lowest px-3 py-2 text-sm";

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className={pageTitle}>Companies</h1>
        <Link href="/admin/tenants/new">
          <Button icon="add">New company</Button>
        </Link>
      </div>
      <div className="flex flex-wrap gap-3">
        <input
          aria-label="Search"
          placeholder="Search name or admin email"
          defaultValue={q}
          onChange={(e) => set("q", e.target.value)}
          className={`${field} min-w-60 flex-1`}
        />
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => set("status", e.target.value)}
          className={field}
        >
          <option value="">All statuses</option>
          {["active", "trialing", "past_due", "incomplete", "canceled", "none", "suspended"].map(
            (s) => (
              <option key={s} value={s}>
                {s.replace("_", " ")}
              </option>
            ),
          )}
        </select>
      </div>
      {isError && (
        <Notice tone="error">
          Could not load companies.{" "}
          <button className="underline" onClick={() => void refetch()}>
            Retry
          </button>
        </Notice>
      )}
      {isLoading && (
        <div className="space-y-2">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-12 w-full" />
          ))}
        </div>
      )}
      {data && rows.length === 0 && (
        <EmptyState
          icon="domain"
          title="No companies"
          text={
            companies.length ? "No company matches the filters." : "Provision the first company."
          }
        />
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto border border-outline-variant bg-surface">
          <table className="w-full text-left text-sm">
            <thead className="border-b-2 border-outline-variant text-xs tracking-widest text-on-surface-variant uppercase">
              <tr>
                {[
                  "Company",
                  "Admins",
                  "Users",
                  "Document packs",
                  "Subscription",
                  "Members",
                  "Documents",
                  "Data source",
                ].map((h) => (
                  <th key={h} className="px-4 py-3">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id} className="border-b border-outline-variant last:border-0">
                  <td className="px-4 py-3 font-bold text-primary">
                    <Link href={`/admin/tenants/${t.id}`} className="hover:underline">
                      {t.name}
                    </Link>
                    {newRequests?.some((r) => r.tenant_id === t.id) && (
                      <span className="ml-2">
                        <Chip tone="warning">new request</Chip>
                      </span>
                    )}
                    {t.status !== "active" && (
                      <span className="ml-2">
                        <StatusChip value={t.status} />
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3">{t.admin_emails.join(", ") || "-"}</td>
                  <td className="px-4 py-3">{t.seats ?? "-"}</td>
                  <td className="px-4 py-3">{t.doc_packs ?? "-"}</td>
                  <td className="px-4 py-3">
                    <StatusChip value={t.subscription_status} />
                  </td>
                  <td className="px-4 py-3">{t.member_count}</td>
                  <td className="px-4 py-3">{t.document_count}</td>
                  <td className="px-4 py-3">
                    {t.data_source_kind ? `${t.data_source_kind} ` : "platform "}
                    {t.data_source_status && <StatusChip value={t.data_source_status} />}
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

export default function TenantsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-40 w-full" />}>
      <Tenants />
    </Suspense>
  );
}
