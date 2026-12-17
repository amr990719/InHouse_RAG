"use client";

import Link from "next/link";
import { limitDismissed, useAppDispatch, useAppSelector } from "@inhouse/store";
import { useRole } from "@/lib/tenant";
import { Button, Dialog } from "../ui";

const TITLES: Record<string, string> = {
  limit_exceeded: "Limit reached",
  plan_required: "Contact us to activate",
  subscription_inactive: "Your payment period ended",
  tenant_read_only: "Your payment period ended",
  tenant_suspended: "Workspace suspended",
};

/** Mounted once in the app layout; opened by useLimitHandler. */
export function LimitDialog() {
  const info = useAppSelector((s) => s.limit.info);
  const dispatch = useAppDispatch();
  const { isAdmin } = useRole();
  if (!info) return null;
  const close = () => dispatch(limitDismissed());
  const billing = info.code !== "tenant_suspended";
  return (
    <Dialog
      title={TITLES[info.code] ?? "Not available"}
      onClose={close}
      footer={
        <>
          <Button variant="secondary" onClick={close}>
            Close
          </Button>
          {billing &&
            (isAdmin ? (
              <Link
                href="/settings/billing"
                onClick={close}
                className="inline-flex items-center justify-center bg-primary px-5 py-2.5 text-sm font-bold text-on-primary hover:bg-primary-container"
              >
                Contact us in Billing
              </Link>
            ) : (
              <span className="self-center text-xs text-on-surface-variant">
                Ask your workspace admin.
              </span>
            ))}
        </>
      }
    >
      <p>
        {info.limit === "members" && info.max !== undefined
          ? `All ${info.max} users are in use. Request more users in Billing.`
          : info.message}
      </p>
      {info.max !== undefined && info.used !== undefined && (
        <p className="text-on-surface-variant">
          {info.limit ? `${info.limit.replace(/_/g, " ")}: ` : ""}
          {info.used} of {info.max} used.
        </p>
      )}
    </Dialog>
  );
}
