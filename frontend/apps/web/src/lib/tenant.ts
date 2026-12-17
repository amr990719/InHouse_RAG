"use client";

import { useCallback } from "react";
import {
  useListGroupsQuery,
  useMeQuery,
  useWorkspace,
  type OrgOut,
  type Role,
} from "@inhouse/api-client";
import { limitHit, useAppDispatch } from "@inhouse/store";
import { parseLimitError } from "./limits";

/** The user's role in their workspace (null while loading). */
export function useRole(): { role: Role | null; isAdmin: boolean; isOperator: boolean } {
  const { org } = useWorkspace();
  const { data: me } = useMeQuery();
  const role = org?.role ?? null;
  return {
    role,
    isAdmin: role === "admin",
    isOperator: me?.is_operator ?? false,
  };
}

/** Returns a function that opens the LimitDialog for a limit error. True means it was one. */
export function useLimitHandler(): (err: unknown) => boolean {
  const dispatch = useAppDispatch();
  return useCallback(
    (err) => {
      const info = parseLimitError(err);
      if (info) dispatch(limitHit(info));
      return info !== null;
    },
    [dispatch],
  );
}

/** Same result shape as useListGroupsQuery, limited to the workspace's groups. */
export function useOrgGroups() {
  const { org } = useWorkspace();
  const q = useListGroupsQuery();
  // Until the workspace loads, show everything rather than flash an empty library.
  return { ...q, data: q.data && org ? q.data.filter((g) => g.org_id === org.id) : q.data };
}

export type BannerKind = "incomplete" | "past_due" | "canceled" | "read_only" | "suspended";

/** Which tenant-state banner (if any) the workspace needs. */
export function bannerKind(org: OrgOut | null): BannerKind | null {
  if (!org) return null;
  const s = org.subscription_status;
  if (s === "suspended") return "suspended";
  if (s === "incomplete") return "incomplete";
  if (s === "past_due") return "past_due";
  if (s === "canceled") return "canceled";
  return org.read_only ? "read_only" : null;
}
