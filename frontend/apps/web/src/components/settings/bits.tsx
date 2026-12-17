"use client";

import type { ReactNode } from "react";
import { Chip, Icon, PageHeader } from "../ui";

export function Skeleton({ className = "h-5 w-full" }: { className?: string }) {
  return <div aria-hidden className={`animate-pulse bg-outline-variant/40 ${className}`} />;
}

export function SectionSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading"
      className="space-y-3 border border-outline-variant bg-surface p-6"
    >
      <Skeleton className="h-6 w-1/3" />
      <Skeleton />
      <Skeleton className="h-5 w-2/3" />
    </div>
  );
}

export function Section({
  title,
  children,
  aside,
}: {
  title: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="space-y-3 border border-outline-variant bg-surface p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-headline text-xl font-bold text-primary">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export function Banner({ children }: { children: ReactNode }) {
  return (
    <p
      role="status"
      className="flex items-start gap-2 border border-outline-variant bg-surface-container px-3 py-2 text-sm text-on-surface"
    >
      <Icon name="info" className="mt-0.5" />
      <span>{children}</span>
    </p>
  );
}

export function Meter({ label, used, max }: { label: string; used: number; max: number | null }) {
  const pct = max ? Math.min(100, Math.round((used / max) * 100)) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm">
        <span>{label}</span>
        <span className="text-on-surface-variant">
          {used.toLocaleString()} / {max === null ? "unlimited" : max.toLocaleString()}
        </span>
      </div>
      {max !== null && (
        <div
          role="progressbar"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={max}
          aria-valuenow={Math.min(used, max)}
          className="h-2 bg-surface-container"
        >
          <div
            className={`h-full ${pct >= 90 ? "bg-error" : "bg-primary"}`}
            style={{ width: `${pct}%` }}
          />
        </div>
      )}
    </div>
  );
}

export function limitLabel(key: string): string {
  const s = key.replace(/_/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

const STATUS: Record<
  string,
  { tone: "neutral" | "primary" | "success" | "error"; text: string; why: string }
> = {
  incomplete: {
    tone: "neutral",
    text: "incomplete",
    why: "Waiting for your first payment: contact us.",
  },
  active: { tone: "success", text: "active", why: "Your subscription is active." },
  past_due: {
    tone: "error",
    text: "payment period ended",
    why: "Payment period ended: contact us to renew.",
  },
  canceled: {
    tone: "error",
    text: "canceled",
    why: "The subscription ended. Contact us to restore access.",
  },
};

export function statusInfo(status: string) {
  return STATUS[status] ?? { tone: "neutral" as const, text: status, why: "" };
}

export function StatusChip({ status }: { status: string }) {
  const s = statusInfo(status);
  return <Chip tone={s.tone}>{s.text}</Chip>;
}

export function formatMoney(cents: number, currency: string): string {
  return new Intl.NumberFormat("en", {
    style: "currency",
    currency: currency.toUpperCase(),
  }).format(cents / 100);
}

export function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString("en", { dateStyle: "medium" }) : "-";
}

export function PageTitle({
  children,
  sub,
  eyebrow = "Workspace",
}: {
  children: ReactNode;
  sub?: string;
  eyebrow?: string;
}) {
  return <PageHeader eyebrow={eyebrow} title={children} description={sub} />;
}
