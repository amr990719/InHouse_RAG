import Link from "next/link";
import { AuthForm } from "@/components/AuthForm";
import { signupAllowed } from "../signup-allowed";

export const dynamic = "force-dynamic";

export default async function SignUpPage() {
  if (await signupAllowed()) return <AuthForm mode="sign-up" />;
  return (
    <main className="flex min-h-screen items-center justify-center bg-surface-container-low px-4">
      <div className="w-full max-w-md space-y-3 border border-outline-variant bg-surface p-6">
        <h1 className="font-headline text-2xl font-bold text-primary">Sign up is closed</h1>
        <p className="text-sm text-on-surface-variant">
          Accounts are created by your administrator.
        </p>
        <Link href="/sign-in" className="text-sm font-semibold text-primary underline">
          Sign in
        </Link>
      </div>
    </main>
  );
}
