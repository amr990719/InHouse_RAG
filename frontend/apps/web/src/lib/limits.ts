import type { LimitInfo } from "@inhouse/store";

const PAYMENT_CODES = ["limit_exceeded", "plan_required", "subscription_inactive"];
const FORBIDDEN_CODES = ["tenant_read_only", "tenant_suspended"];

/** Reads a plan/tenant refusal (402 or 403 with `detail.code`) from an RTK Query error or a plain `{status, data}`. */
export function parseLimitError(err: unknown): LimitInfo | null {
  const e = err as { status?: unknown; data?: { detail?: unknown } } | null | undefined;
  const d = e?.data?.detail as Record<string, unknown> | string | undefined;
  if (!d || typeof d !== "object" || typeof d.code !== "string") return null;
  const allowed = e?.status === 402 ? PAYMENT_CODES : e?.status === 403 ? FORBIDDEN_CODES : [];
  if (!allowed.includes(d.code)) return null;
  return {
    code: d.code,
    limit: typeof d.limit === "string" ? d.limit : undefined,
    used: typeof d.used === "number" ? d.used : undefined,
    max: typeof d.max === "number" ? d.max : undefined,
    plan: typeof d.plan === "string" ? d.plan : undefined,
    message:
      typeof d.message === "string" ? d.message : "This action is not available on your plan.",
  };
}
