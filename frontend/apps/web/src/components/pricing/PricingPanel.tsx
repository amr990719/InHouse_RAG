"use client";

import { useWorkspace } from "@inhouse/api-client";
import { CONTACT_EMAIL } from "@/lib/config";
import { PriceCalculator } from "./PriceCalculator";
import { RequestForm } from "./RequestForm";

export function PricingPanel() {
  const { org } = useWorkspace();
  const canRequest = org?.role === "admin";

  return (
    <PriceCalculator
      action={({ seats, docPacks }) => (
        <div className="space-y-2">
          {canRequest && org ? (
            <RequestForm orgId={org.id} seats={seats} docPacks={docPacks} />
          ) : (
            <>
              <a
                href={`mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(`Quote request: ${seats} users, ${docPacks} document packs`)}`}
                className="inline-block bg-primary px-5 py-2.5 text-center text-sm font-bold text-on-primary hover:bg-primary-container"
              >
                Contact us for a quote
              </a>
              <p className="text-sm text-on-surface-variant">
                {org ? "Ask your workspace admin to request a quote, or write to " : "Write to "}
                {CONTACT_EMAIL}.
              </p>
            </>
          )}
        </div>
      )}
    />
  );
}
