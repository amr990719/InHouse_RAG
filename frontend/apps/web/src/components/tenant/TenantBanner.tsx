"use client";

import Link from "next/link";
import { bannerKind, useRole, type BannerKind } from "@/lib/tenant";
import type { OrgOut } from "@inhouse/api-client";
import { Banner } from "../ui";

const TEXT: Record<
  BannerKind,
  { tone: "info" | "warning" | "error"; text: string; admin: string }
> = {
  incomplete: {
    tone: "info",
    text: "Contact us to activate your workspace",
    admin: "Contact us to activate",
  },
  past_due: {
    tone: "warning",
    text: "Your payment period ended. Renew to keep full access.",
    admin: "Renew in Billing",
  },
  canceled: {
    tone: "warning",
    text: "Your payment period ended. The workspace is read-only.",
    admin: "Contact us in Billing",
  },
  read_only: {
    tone: "warning",
    text: "Your payment period ended. The workspace is read-only.",
    admin: "Contact us in Billing",
  },
  suspended: { tone: "error", text: "This workspace is suspended.", admin: "" },
};

/** Fixed-height row under the header (height = --banner-h set by the layout). */
export function TenantBanner({ org }: { org: OrgOut | null }) {
  const { isAdmin } = useRole();
  const kind = bannerKind(org);
  if (!kind) return null;
  const t = TEXT[kind];
  return (
    <Banner
      tone={t.tone}
      className="h-(--banner-h)"
      action={
        isAdmin && t.admin ? (
          <Link href="/settings/billing" className="shrink-0 font-bold underline">
            {t.admin}
          </Link>
        ) : undefined
      }
    >
      {t.text}
      {!isAdmin && kind !== "suspended" && ". Ask your workspace admin."}
    </Banner>
  );
}
