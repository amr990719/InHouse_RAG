"use client";

import { useWorkspace } from "@inhouse/api-client";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { Notice } from "../ui";
import { SectionSkeleton } from "./bits";

/** Renders children only for admins; members are sent to the library. */
export function SettingsGate({ children }: { children: ReactNode }) {
  const { org, isLoading, isError } = useWorkspace();
  const router = useRouter();
  const allowed = org?.role === "admin";
  useEffect(() => {
    if (org && !allowed) router.replace("/library");
  }, [org, allowed, router]);
  if (isError) return <Notice tone="error">Could not load your account.</Notice>;
  if (isLoading || !org || !allowed) return <SectionSkeleton />;
  return <>{children}</>;
}
