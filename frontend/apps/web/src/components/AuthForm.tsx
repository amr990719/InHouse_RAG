"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ComponentProps, type FormEvent } from "react";
import { signedIn, useAppDispatch } from "@inhouse/store";
import { Button, DotPattern, Icon, Notice, TextField } from "./ui";

/** Password-style field with a show/hide toggle (also used for API keys). */
export function SecretField(props: ComponentProps<typeof TextField>) {
  const [shown, setShown] = useState(false);
  return (
    <div>
      <TextField {...props} type={shown ? "text" : "password"} />
      <label className="mt-1 flex items-center gap-2 text-xs text-on-surface-variant">
        <input
          type="checkbox"
          checked={shown}
          onChange={(e) => setShown(e.target.checked)}
          className="size-3.5 accent-primary"
        />
        Show
      </label>
    </div>
  );
}

const BRAND_POINTS = [
  { icon: "memory", text: "The built-in model runs in-house, with no API key." },
  { icon: "format_quote", text: "Every answer cites the file and page it used." },
  { icon: "visibility_off", text: "Your chats stay private, even from admins." },
];

export function AuthForm({
  mode,
  signupAllowed = true,
}: {
  mode: "sign-in" | "sign-up";
  signupAllowed?: boolean;
}) {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isSignIn = mode === "sign-in";

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    if (!isSignIn && form.get("password") !== form.get("confirm")) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    const res = await fetch(`/api/session/${mode}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        email: String(form.get("email")).trim(),
        password: form.get("password"),
      }),
    });
    const body = (await res.json().catch(() => ({}))) as {
      detail?: string;
      user?: { id: string; email: string };
    };
    if (!res.ok || !body.user) {
      setError(body.detail ?? "Something went wrong. Please try again.");
      setBusy(false);
      return;
    }
    dispatch(signedIn(body.user));
    router.replace("/library");
  }

  return (
    <main className="grid min-h-screen bg-surface-container-low lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      {/* Brand panel */}
      <section className="relative hidden overflow-hidden bg-primary p-12 text-on-primary lg:flex lg:flex-col">
        <DotPattern className="opacity-[0.07]" />
        <Link href="/" className="relative flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center bg-on-primary/10 text-on-primary-container">
            <Icon name="shield_lock" className="!text-xl" />
          </span>
          <span className="font-headline text-lg font-bold tracking-tight">inhouse</span>
        </Link>
        <div className="relative my-auto max-w-md space-y-8 py-12">
          <h2 className="font-headline text-[clamp(2rem,1.2rem+2vw,3rem)] leading-[1.05] font-extrabold tracking-tight">
            Your documents stay yours.{" "}
            <span className="text-on-primary-container">Your answers come with sources.</span>
          </h2>
          <ul className="space-y-4">
            {BRAND_POINTS.map((p) => (
              <li key={p.text} className="flex items-center gap-3 text-on-primary/85">
                <span className="flex size-9 shrink-0 items-center justify-center bg-on-primary/10 text-on-primary-container">
                  <Icon name={p.icon} className="!text-lg" />
                </span>
                {p.text}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-on-primary/60">Private RAG that runs in-house.</p>
      </section>

      {/* Form */}
      <div className="flex items-center justify-center px-4 py-10">
        <div className="w-full max-w-md">
          <Link href="/" className="mb-8 flex items-center gap-2.5 text-primary lg:hidden">
            <span className="flex size-9 items-center justify-center bg-primary text-on-primary">
              <Icon name="shield_lock" className="!text-xl" />
            </span>
            <span className="font-headline text-lg font-bold tracking-tight">inhouse</span>
          </Link>
          <form
            method="post"
            onSubmit={submit}
            className="space-y-5 border border-outline-variant bg-surface-container-lowest p-6 shadow-card sm:p-8"
          >
            <div className="space-y-2">
              <p className="text-[11px] font-semibold tracking-[0.2em] text-secondary uppercase">
                {isSignIn ? "Welcome back" : "You're invited"}
              </p>
              <h1 className="font-headline text-[clamp(1.6rem,1.2rem+1.2vw,2.25rem)] leading-tight font-extrabold tracking-tight text-primary">
                {isSignIn ? "Sign in" : "Accept your invite"}
              </h1>
              <p className="text-sm text-on-surface-variant">
                {isSignIn
                  ? "Sign in to your company's knowledge base."
                  : "Use the email address your invite was sent to and a password of at least 8 characters."}
              </p>
            </div>
            {error && <Notice tone="error">{error}</Notice>}
            <TextField
              id="email"
              name="email"
              type="email"
              label="Email"
              autoComplete="email"
              autoFocus
              required
            />
            <SecretField
              id="password"
              name="password"
              label="Password"
              autoComplete={isSignIn ? "current-password" : "new-password"}
              minLength={8}
              required
              hint={isSignIn ? undefined : "At least 8 characters."}
            />
            {!isSignIn && (
              <SecretField
                id="confirm"
                name="confirm"
                label="Repeat password"
                autoComplete="new-password"
                minLength={8}
                required
              />
            )}
            <Button type="submit" loading={busy} className="w-full">
              {isSignIn ? "Sign in" : "Create account"}
            </Button>
            <p className="text-sm text-on-surface-variant">
              Companies are set up by us.{" "}
              <Link href="/pricing" className="font-semibold text-primary underline">
                See pricing
              </Link>
            </p>
            {(!isSignIn || signupAllowed) && (
              <p className="text-sm text-on-surface-variant">
                {isSignIn ? "Invited? " : "Already have an account? "}
                <Link
                  href={isSignIn ? "/sign-up" : "/sign-in"}
                  className="font-semibold text-primary underline"
                >
                  {isSignIn ? "Accept your invite" : "Sign in"}
                </Link>
              </p>
            )}
          </form>
        </div>
      </div>
    </main>
  );
}
