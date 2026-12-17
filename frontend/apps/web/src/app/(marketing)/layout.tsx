import Link from "next/link";

const LINKS = [
  { href: "/#how", label: "How it works" },
  { href: "/pricing", label: "Pricing" },
  { href: "/sign-in", label: "Sign in" },
];

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-surface-container-low">
      <header className="border-b-2 border-primary-container bg-primary text-on-primary">
        <div className="flex h-14 items-center px-(--page-px)">
          <Link href="/" className="mr-auto font-headline text-base font-bold tracking-tight">
            inhouse
          </Link>
          <nav aria-label="Main" className="flex gap-6 text-sm font-medium">
            {LINKS.map((l) => (
              <Link key={l.href} href={l.href} className="text-on-primary/60 hover:text-on-primary">
                {l.label}
              </Link>
            ))}
          </nav>
        </div>
      </header>
      <main className="px-(--page-px) py-[clamp(2rem,5vw,4rem)]">{children}</main>
      <footer className="px-(--page-px) pb-8 text-xs text-on-surface-variant">
        inhouse. Private RAG that runs in-house. Your documents stay yours.
      </footer>
    </div>
  );
}
