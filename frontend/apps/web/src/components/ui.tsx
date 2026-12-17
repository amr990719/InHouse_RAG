"use client";

import Link from "next/link";
import {
  useEffect,
  useId,
  useRef,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import type { ButtonHTMLAttributes, InputHTMLAttributes, SelectHTMLAttributes } from "react";

export function Icon({ name, className = "" }: { name: string; className?: string }) {
  return (
    <span className={`icon text-base ${className}`} aria-hidden>
      {name}
    </span>
  );
}

/** Decorative dot grid (as on the landing page). The parent needs `relative overflow-hidden`. */
export function DotPattern({ className = "" }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={`pointer-events-none absolute inset-0 [background-image:radial-gradient(currentColor_1px,transparent_1px)] [background-size:20px_20px] ${className}`}
    />
  );
}

const tileSizes = {
  sm: ["size-9", "!text-lg"],
  md: ["size-11", "!text-xl"],
  lg: ["size-16", "!text-3xl"],
} as const;
const tileTones = {
  soft: "bg-primary-fixed text-primary",
  solid: "bg-primary text-on-primary",
  neutral: "bg-surface-container-high text-on-surface-variant",
} as const;

/** A square icon block, the house way to give a card or row a visual anchor. */
export function IconTile({
  icon,
  size = "md",
  tone = "soft",
  className = "",
}: {
  icon: string;
  size?: keyof typeof tileSizes;
  tone?: keyof typeof tileTones;
  className?: string;
}) {
  const [box, glyph] = tileSizes[size];
  // The glyph sits in an inner span: the global `.icon` rule sets `display`, which would
  // otherwise override layout classes (such as `hidden`) passed in `className`.
  return (
    <span
      aria-hidden
      className={`flex shrink-0 items-center justify-center ${box} ${tileTones[tone]} ${className}`}
    >
      <Icon name={icon} className={glyph} />
    </span>
  );
}

/** Page heading: small eyebrow, large headline, optional description and actions. */
export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  children,
}: {
  eyebrow?: string;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="space-y-2">
      {eyebrow && (
        <p className="text-[11px] font-semibold tracking-[0.2em] text-secondary uppercase">
          {eyebrow}
        </p>
      )}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="min-w-0 font-headline text-[clamp(1.6rem,1.2rem+1.2vw,2.25rem)] leading-tight font-extrabold tracking-tight text-primary">
          {title}
        </h1>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      {description && <p className="max-w-2xl text-sm text-on-surface-variant">{description}</p>}
      {children}
    </header>
  );
}

const buttonVariants = {
  primary: "bg-primary text-on-primary shadow-sm hover:bg-primary-container hover:shadow-card",
  secondary:
    "border border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:border-outline hover:text-primary",
  danger: "bg-error text-on-error hover:opacity-90",
} as const;

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof buttonVariants;
  icon?: string;
  loading?: boolean;
  compact?: boolean;
}

export function Button({
  variant = "primary",
  icon,
  loading,
  compact,
  disabled,
  children,
  className = "",
  ...props
}: ButtonProps) {
  return (
    <button
      aria-busy={loading || undefined}
      className={`inline-flex items-center justify-center gap-2 ${compact ? "px-3 py-1.5" : "px-5 py-2.5"} text-sm font-bold transition-all active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 ${buttonVariants[variant]} ${className}`}
      disabled={disabled || loading}
      {...props}
    >
      {icon && (
        <Icon
          name={loading ? "progress_activity" : icon}
          className={loading ? "animate-spin" : ""}
        />
      )}
      {children}
    </button>
  );
}

const fieldClass =
  "block w-full border border-outline-variant bg-surface-container-lowest px-3 py-2.5 text-sm text-on-surface outline-none transition-shadow placeholder:text-outline hover:border-outline focus:border-primary focus:shadow-[0_0_0_3px_var(--color-primary-fixed)] focus-visible:outline-none disabled:opacity-50";

function Label({ id, children }: { id: string; children: ReactNode }) {
  return (
    <label
      htmlFor={id}
      className="mb-1 block text-xs font-semibold tracking-widest text-on-surface-variant uppercase"
    >
      {children}
    </label>
  );
}

export function TextField({
  id,
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { id: string; label: string; hint?: string }) {
  return (
    <div>
      <Label id={id}>{label}</Label>
      <input id={id} className={fieldClass} {...props} />
      {hint && <p className="mt-1 text-xs text-on-surface-variant">{hint}</p>}
    </div>
  );
}

export function SelectField({
  id,
  label,
  options,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & {
  id: string;
  label: string;
  options: { value: string; label: string }[];
}) {
  return (
    <div>
      <Label id={id}>{label}</Label>
      <select id={id} className={fieldClass} {...props}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

const chipTones = {
  warning: "bg-warning-container text-on-warning-container",
  neutral: "bg-surface-container text-on-surface-variant",
  primary: "bg-primary-fixed text-on-primary-fixed",
  success: "bg-success-container text-on-success-container",
  error: "bg-error-container text-on-error-container",
} as const;

export function Chip({
  tone = "neutral",
  icon,
  children,
}: {
  tone?: keyof typeof chipTones;
  icon?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 text-xs font-bold ${chipTones[tone]}`}
    >
      {icon && <Icon name={icon} className="!text-xs" />}
      {children}
    </span>
  );
}

export function Notice({ tone, children }: { tone: "error" | "success"; children: ReactNode }) {
  const cls =
    tone === "error"
      ? "border-error bg-error-container text-on-error-container"
      : "border-success bg-success-container text-on-success-container";
  return (
    <p role={tone === "error" ? "alert" : "status"} className={`border px-3 py-2 text-sm ${cls}`}>
      {children}
    </p>
  );
}

export function EmptyState({
  icon,
  title,
  text,
  action,
}: {
  icon: string;
  title: string;
  text: string;
  action?: ReactNode;
}) {
  return (
    <div className="relative overflow-hidden border border-outline-variant bg-surface-container-lowest px-6 py-14 text-center sm:px-16">
      <DotPattern className="text-outline-variant opacity-60" />
      <div className="relative flex flex-col items-center">
        <IconTile icon={icon} size="lg" className="mb-5" />
        <h3 className="mb-2 font-headline text-xl font-bold text-primary">{title}</h3>
        <p className="mb-6 max-w-md text-on-surface-variant">{text}</p>
        {action}
      </div>
    </div>
  );
}

const FOCUSABLE =
  'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

/** Modal dialog: traps Tab, closes on Esc or backdrop click, returns focus to the opener. */
export function Dialog({
  title,
  onClose,
  children,
  footer,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const box = ref.current;
    (box?.querySelector<HTMLElement>(FOCUSABLE) ?? box)?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current();
        return;
      }
      if (e.key !== "Tab" || !box) return;
      const items = [...box.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (items.length === 0) {
        e.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === box)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      opener?.focus();
    };
  }, []);

  // A portal keeps dialogs out of any surrounding <form>.
  return createPortal(
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-on-primary-fixed/50 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="w-full max-w-md border border-outline-variant bg-surface-container-lowest shadow-card-hover outline-none"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b-2 border-primary-container bg-primary px-5 py-3 text-on-primary">
          <h2 id={titleId} className="font-headline text-lg font-bold">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="text-on-primary/70 hover:text-on-primary"
          >
            <Icon name="close" />
          </button>
        </div>
        <div className="space-y-3 p-5 text-sm text-on-surface">{children}</div>
        {footer && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-outline-variant px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}

/** Usage bar. Amber from 80%, red from 100%. `max` null or 0 means unlimited (no bar). */
export function Meter({
  label,
  value,
  max,
  unit = "",
}: {
  label: string;
  value: number;
  max: number | null;
  unit?: string;
}) {
  if (!max) {
    return (
      <div className="text-sm">
        <span className="font-semibold text-on-surface">{label}</span>{" "}
        <span className="text-on-surface-variant">
          {value}
          {unit} used, unlimited
        </span>
      </div>
    );
  }
  const ratio = value / max;
  const tone = ratio >= 1 ? "bg-error" : ratio >= 0.8 ? "bg-warning" : "bg-primary";
  return (
    <div>
      <div className="mb-1 flex justify-between gap-2 text-sm">
        <span className="font-semibold text-on-surface">{label}</span>
        <span className="text-on-surface-variant">
          {value}
          {unit} of {max}
          {unit}
        </span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={Math.min(value, max)}
        aria-valuetext={`${value} of ${max}${unit}`}
        className="h-2 bg-surface-container"
      >
        <div className={`h-full ${tone}`} style={{ width: `${Math.min(100, ratio * 100)}%` }} />
      </div>
    </div>
  );
}

/** Link-based tab row (each tab is a route). Marks the tab whose href is the current path. */
export function TabNav({
  tabs,
  current,
  label,
}: {
  tabs: { href: string; label: string; icon?: string }[];
  current: string;
  label: string;
}) {
  return (
    <nav
      aria-label={label}
      className="flex gap-0.5 overflow-x-auto border-b-2 border-outline-variant"
    >
      {tabs.map((t) => {
        const active = current === t.href || current.startsWith(`${t.href}/`);
        return (
          <Link
            key={t.href}
            href={t.href}
            aria-current={active ? "page" : undefined}
            className={`-mb-0.5 flex shrink-0 items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium whitespace-nowrap ${
              active
                ? "border-primary text-primary"
                : "border-transparent text-on-surface-variant hover:text-primary"
            }`}
          >
            {t.icon && <Icon name={t.icon} />}
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}

/** Button-based tabs for in-page switching (roving arrow keys). Panels are the caller's job. */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  function onKey(e: ReactKeyboardEvent<HTMLButtonElement>, i: number) {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    onChange(tabs[(i + step + tabs.length) % tabs.length].id);
  }
  return (
    <div
      role="tablist"
      aria-label={label}
      className="flex gap-0.5 overflow-x-auto border-b-2 border-outline-variant"
    >
      {tabs.map((t, i) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          id={`tab-${t.id}`}
          aria-selected={t.id === value}
          tabIndex={t.id === value ? 0 : -1}
          onClick={() => onChange(t.id)}
          onKeyDown={(e) => onKey(e, i)}
          className={`-mb-0.5 shrink-0 border-b-2 px-4 py-2.5 text-sm font-medium whitespace-nowrap ${
            t.id === value
              ? "border-primary text-primary"
              : "border-transparent text-on-surface-variant hover:text-primary"
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div aria-hidden className={`animate-pulse bg-surface-container ${className}`} />;
}

const bannerTones = {
  info: "border-primary-container bg-primary-fixed text-on-primary-fixed",
  warning: "border-warning bg-warning-container text-on-warning-container",
  error: "border-error bg-error-container text-on-error-container",
} as const;

/** Full-width status row with an optional action. */
export function Banner({
  tone,
  children,
  action,
  className = "",
}: {
  tone: keyof typeof bannerTones;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-center gap-3 border-b px-(--page-px) text-sm font-medium ${bannerTones[tone]} ${className}`}
    >
      <Icon name={tone === "info" ? "info" : "warning"} />
      <div className="min-w-0 flex-1 truncate">{children}</div>
      {action}
    </div>
  );
}
