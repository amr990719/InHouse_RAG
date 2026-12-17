import { useListOrgsQuery, useMeQuery, type MeOut, type OrgOut } from "./generated";

/** The user's one workspace id. `workspace_id` is read defensively until the client is regenerated. */
export function workspaceId(me: MeOut | undefined): string | undefined {
  const w = (me as { workspace_id?: unknown } | undefined)?.workspace_id;
  return typeof w === "string" ? w : me?.default_org_id;
}

/** The user's workspace (null while loading). */
export function useWorkspace(): { org: OrgOut | null; isLoading: boolean; isError: boolean } {
  const me = useMeQuery();
  const orgs = useListOrgsQuery(undefined, { skip: !me.data });
  const id = workspaceId(me.data);
  return {
    org: orgs.data?.find((o) => o.id === id) ?? null,
    isLoading: me.isLoading || orgs.isLoading,
    isError: me.isError || orgs.isError,
  };
}
