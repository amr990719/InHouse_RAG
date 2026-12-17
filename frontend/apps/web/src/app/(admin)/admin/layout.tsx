"use client";

import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { useMeQuery } from "@inhouse/api-client";
import { Skeleton } from "@/components/admin/parts";

export default function AdminLayout({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMeQuery();
  // Client guard only; the backend answers 404 to non-operators.
  if (!isLoading && !me?.is_operator) notFound();
  return (
    <div className="min-h-screen bg-surface-container-low">
      <header className="sticky top-0 z-10 flex h-14 items-center gap-4 border-b-2 border-outline bg-tertiary px-[var(--page-px)] text-white">
        <Link href="/admin/tenants" className="flex items-center gap-2 font-headline font-bold">
          <span className="bg-white px-2 py-0.5 text-[11px] font-semibold tracking-[0.2em] text-tertiary uppercase">
            Operator
          </span>
          Console
        </Link>
        <Link href="/admin/tenants" className="text-sm opacity-60 hover:opacity-100">
          Companies
        </Link>
        <Link href="/admin/requests" className="text-sm opacity-60 hover:opacity-100">
          Requests
        </Link>
        <Link href="/library" className="ml-auto text-sm font-semibold hover:underline">
          ← Back to app
        </Link>
        <span className="text-sm opacity-60">{me?.email}</span>
      </header>
      <main className="mx-auto max-w-[1280px] space-y-6 px-[var(--page-px)] py-6">
        {isLoading ? <Skeleton className="h-40 w-full" /> : children}
      </main>
    </div>
  );
}
