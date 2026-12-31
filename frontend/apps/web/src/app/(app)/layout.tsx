"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type CSSProperties } from "react";
import { api, useMeQuery, useWorkspace } from "@inhouse/api-client";
import { signedOut, useAppDispatch } from "@inhouse/store";
import { LimitDialog } from "@/components/tenant/LimitDialog";
import { TenantBanner } from "@/components/tenant/TenantBanner";
import { UsageSummary } from "@/components/tenant/UsageSummary";
import { EmptyState, Icon } from "@/components/ui";
import { bannerKind, useRole } from "@/lib/tenant";

const NAV = [
  { href: "/library", label: "Library", icon: "folder_open" },
  { href: "/chat", label: "Chat", icon: "chat", chat: true },
  { href: "/agents", label: "Agents", icon: "smart_toy", admin: true },
  { href: "/settings", label: "Settings", icon: "settings", admin: true },
  { href: "/admin", label: "Admin", icon: "shield_person", operator: true },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const dispatch = useAppDispatch();
  const { data: me, error } = useMeQuery();
  const { org } = useWorkspace();
  const { isAdmin, isOperator } = useRole();
  const kind = bannerKind(org);
  // Members chat and read; a company's admins set things up and do not chat.
  const nav = NAV.filter((i) =>
    i.operator ? isOperator : i.chat ? !!me?.can_chat : !i.admin || isAdmin || !org,
  );

  // The proxy clears dead sessions; a 401 here means we are signed out.
  useEffect(() => {
    if ((error as { status?: number } | undefined)?.status === 401) router.replace("/sign-in");
  }, [error, router]);

  async function signOut() {
    await fetch("/api/session/sign-out", { method: "POST" });
    dispatch(signedOut());
    dispatch(api.util.resetApiState());
    router.replace("/sign-in");
  }

  return (
    <div
      className="min-h-screen bg-surface-container-low"
      style={{ "--banner-h": kind && kind !== "suspended" ? "2.5rem" : "0px" } as CSSProperties}
    >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-bold focus:text-primary"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-50 border-b-2 border-primary-container bg-primary text-on-primary">
        <div className="flex flex-wrap items-center sm:flex-nowrap sm:px-(--page-px)">
          <Link href="/library" className="flex h-14 items-center gap-2.5 px-4 sm:mr-8 sm:px-0">
            <span className="flex size-8 items-center justify-center bg-on-primary/10 text-on-primary-container">
              <Icon name="shield_lock" className="!text-lg" />
            </span>
            <span className="flex flex-col leading-tight">
              <span className="font-headline text-base font-bold tracking-tight">inhouse</span>
              <span className="text-[9px] font-semibold tracking-[0.2em] text-on-primary/60 uppercase">
                Private knowledge base
              </span>
            </span>
          </Link>
          <div className="order-2 ml-auto flex h-14 items-center gap-4 px-4 text-sm sm:order-3 sm:px-0">
            <UsageSummary />
            {me && <span className="hidden text-on-primary/60 sm:inline">{me.email}</span>}
            <button
              onClick={signOut}
              aria-label="Sign out"
              className="flex items-center gap-1.5 text-on-primary/60 transition-colors hover:text-on-primary"
            >
              <Icon name="logout" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
          <nav
            aria-label="Main"
            className="order-3 flex h-11 w-full items-stretch gap-0.5 overflow-x-auto border-t border-on-primary/15 sm:order-2 sm:h-14 sm:w-auto sm:border-t-0"
          >
            {nav.map((item) => {
              const active = pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`flex shrink-0 items-center gap-2 px-4 text-sm font-medium whitespace-nowrap transition-all ${
                    active
                      ? "border-b-2 border-on-primary bg-on-primary/15 text-on-primary"
                      : "text-on-primary/60 hover:bg-on-primary/10 hover:text-on-primary"
                  }`}
                >
                  <Icon name={item.icon} />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>
      <TenantBanner org={org} />
      <LimitDialog />
      <main
        id="main-content"
        tabIndex={-1}
        className="app-main py-[clamp(1.25rem,2.5vw,2rem)] outline-none"
      >
        {kind === "suspended" ? (
          <EmptyState
            icon="lock"
            title="Workspace suspended"
            text="This workspace is locked. Contact support to restore access."
          />
        ) : (
          children
        )}
      </main>
    </div>
  );
}
