"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { PageTitle } from "@/components/settings/bits";
import { SettingsGate } from "@/components/settings/SettingsGate";

const TABS = [
  { href: "/settings/billing", label: "Billing" },
  { href: "/settings/company", label: "Workspace" },
  { href: "/settings/members", label: "Members" },
  { href: "/settings/access", label: "Access" },
  { href: "/settings/data-source", label: "Data source" },
  { href: "/settings/models", label: "Models" },
  { href: "/settings/usage", label: "Usage" },
];

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="space-y-6">
      <PageTitle sub="Manage your plan, members and models.">Settings</PageTitle>
      <nav
        aria-label="Settings"
        className="flex gap-1 overflow-x-auto border-b-2 border-outline-variant"
      >
        {TABS.map((t) => {
          const active = pathname.startsWith(t.href);
          return (
            <Link
              key={t.href}
              href={t.href}
              aria-current={active ? "page" : undefined}
              className={`-mb-0.5 shrink-0 border-b-2 px-4 py-2 text-sm font-semibold whitespace-nowrap ${
                active
                  ? "border-primary text-primary"
                  : "border-transparent text-on-surface-variant hover:text-primary"
              }`}
            >
              {t.label}
            </Link>
          );
        })}
      </nav>
      <SettingsGate>{children}</SettingsGate>
    </div>
  );
}
