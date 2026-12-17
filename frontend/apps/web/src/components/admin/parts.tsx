"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Button, Chip } from "@/components/ui";

type Tone = "neutral" | "primary" | "success" | "error";

const tones: Record<string, Tone> = {
  active: "success",
  trialing: "primary",
  past_due: "error",
  suspended: "error",
  canceled: "error",
  deleting: "error",
  unhealthy: "error",
  healthy: "success",
  ok: "success",
};

export function StatusChip({ value }: { value: string | null }) {
  if (!value) return <span className="text-on-surface-variant">None</span>;
  return <Chip tone={tones[value] ?? "neutral"}>{value.replace("_", " ")}</Chip>;
}

export const pageTitle =
  "font-headline text-[clamp(1.6rem,1.2rem+1.2vw,2.25rem)] leading-tight font-extrabold tracking-tight text-primary";

export function Skeleton({ className = "h-6 w-full" }: { className?: string }) {
  return <div className={`animate-pulse bg-outline-variant/40 ${className}`} aria-hidden />;
}

export function Meter({ label, used, max }: { label: string; used: number; max: number | null }) {
  const pct = max ? Math.min(100, Math.round((used / max) * 100)) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm">
        <span className="text-on-surface-variant">{label}</span>
        <span className="font-bold text-on-surface">
          {used} / {max ?? "unlimited"}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuenow={used}
        aria-valuemin={0}
        aria-valuemax={max ?? undefined}
        className="h-2 bg-surface-container"
      >
        <div
          className={`h-2 ${pct >= 90 ? "bg-error" : "bg-primary"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      className="m-auto w-[min(32rem,92vw)] border border-outline-variant bg-surface p-6 text-on-surface backdrop:bg-black/40"
    >
      <h2 className="mb-4 font-headline text-xl font-bold text-primary">{title}</h2>
      <div className="space-y-4">{children}</div>
      <div className="mt-4 flex justify-end">
        <Button variant="secondary" compact onClick={onClose}>
          Cancel
        </Button>
      </div>
    </dialog>
  );
}
