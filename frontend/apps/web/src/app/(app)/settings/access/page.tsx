"use client";

import { useMeQuery, useWorkspace } from "@inhouse/api-client";
import { CheckAccess } from "@/components/access/CheckAccess";
import { Departments } from "@/components/access/Departments";
import { FolderAccess } from "@/components/access/FolderAccess";

export default function AccessPage() {
  const { org } = useWorkspace();
  const { data: me } = useMeQuery();
  if (!org || !me) return null;
  // Only a company's admins do not chat. Someone alone in their workspace has nobody to share with.
  if (me.can_chat) {
    return <p className="text-sm">You are the only person here, so there is nothing to set.</p>;
  }
  return (
    <div className="space-y-6">
      <Departments orgId={org.id} />
      <FolderAccess orgId={org.id} />
      <CheckAccess orgId={org.id} />
    </div>
  );
}
