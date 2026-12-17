import { PricingPanel } from "@/components/pricing/PricingPanel";
import { PageHeader } from "@/components/ui";

export const metadata = { title: "Pricing | inhouse" };

export default function PricingPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        eyebrow="Plans"
        title="Pricing"
        description="Companies get accounts for exactly the users they choose. Pick the number of users and document packs you need to see an estimate. The final price is agreed with us."
      >
        <p className="text-sm font-semibold">
          How it works: we agree on users and documents, you pay against a receipt, we activate your
          workspace.
        </p>
      </PageHeader>
      <PricingPanel />
    </div>
  );
}
