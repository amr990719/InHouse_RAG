"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ComponentProps, type FormEvent } from "react";
import { signedIn, useAppDispatch } from "@inhouse/store";
import { Icon, Notice, TextField } from "./ui";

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

const authInput =
  "box-border h-12 w-full rounded-lg border border-outline bg-surface-container-lowest px-3.5 text-base text-on-surface outline-none placeholder:text-on-surface-variant focus:outline-2 focus:-outline-offset-1 focus:outline-primary";

/** An email or password field of the sign-in screens; passwords get an eye button to show them. */
function AuthField({
  id,
  label,
  type,
  hint,
  ...props
}: Omit<ComponentProps<"input">, "id" | "type"> & {
  id: string;
  label: string;
  type: "email" | "password";
  hint?: string;
}) {
  const [shown, setShown] = useState(false);
  const isPassword = type === "password";
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          name={id}
          type={isPassword && shown ? "text" : type}
          className={`${authInput} ${isPassword ? "pr-13" : ""}`}
          {...props}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShown((s) => !s)}
            aria-label={shown ? "Hide password" : "Show password"}
            aria-pressed={shown}
            className="absolute top-0.5 right-0.5 flex size-11 items-center justify-center rounded-lg text-on-surface-variant hover:text-primary"
          >
            <Icon name={shown ? "visibility_off" : "visibility"} className="!text-xl" />
          </button>
        )}
      </div>
      {hint && <p className="text-sm text-on-surface-variant">{hint}</p>}
    </div>
  );
}

function Logo({ onDark }: { onDark?: boolean }) {
  return (
    <Link href="/" className="flex items-center gap-2.5 no-underline">
      <span
        className={`flex size-8 items-center justify-center rounded-lg ${
          onDark ? "bg-on-primary/10" : "bg-primary"
        } text-on-primary-container`}
      >
        <Icon name="shield_lock" className="!text-lg" />
      </span>
      <span
        className={`text-xl font-semibold tracking-[-0.01em] ${onDark ? "text-on-primary" : "text-on-surface"}`}
      >
        inhouse
      </span>
    </Link>
  );
}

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
    <main className="flex min-h-screen bg-surface-container-lowest text-on-surface">
      {/* Brand panel */}
      <section className="hidden min-w-0 flex-1 flex-col justify-between gap-14 bg-primary px-12 pt-10 pb-12 text-on-primary lg:flex">
        <Logo onDark />
        <div aria-hidden className="flex max-w-[440px] flex-col gap-3.5 text-base leading-relaxed">
          <div className="max-w-[85%] self-end rounded-[14px] bg-primary-container px-4 py-2.5">
            What is the hotel limit for business trips?
          </div>
          <div className="flex flex-col gap-3 rounded-[14px] bg-surface-container-lowest px-5 py-[18px] text-on-surface">
            <p>
              Hotels are covered up to <strong className="font-semibold">€140 per night</strong> in
              Germany.
            </p>
            <p className="flex items-center gap-2 text-sm font-medium text-primary">
              <Icon name="description" className="!text-base" />
              Travel policy.pdf, page 4
            </p>
          </div>
        </div>
        <p className="text-[clamp(1.75rem,1.2rem+1.2vw,2rem)] leading-tight font-semibold tracking-[-0.02em]">
          Your documents stay yours.{" "}
          <span className="block text-on-primary-container">Your answers come with sources.</span>
        </p>
      </section>

      {/* Form */}
      <div className="flex min-w-0 flex-1 items-center justify-center px-8 py-14">
        <div className="flex w-full max-w-[360px] flex-col gap-7">
          <div className="lg:hidden">
            <Logo />
          </div>
          <div className="flex flex-col gap-1.5">
            <h1 className="text-[2rem] leading-tight font-semibold tracking-[-0.02em]">
              {isSignIn ? "Sign in" : "Accept your invite"}
            </h1>
            <p className="text-base text-on-surface-variant">
              {isSignIn
                ? "Use your company account."
                : "Use the email address your invite was sent to and a password of at least 8 characters."}
            </p>
          </div>
          <form method="post" onSubmit={submit} className="flex flex-col gap-[18px]">
            {error && <Notice tone="error">{error}</Notice>}
            <AuthField
              id="email"
              type="email"
              label="Email"
              placeholder="name@company.com"
              autoComplete="email"
              autoFocus
              required
            />
            <AuthField
              id="password"
              type="password"
              label="Password"
              placeholder={isSignIn ? "Your password" : "At least 8 characters"}
              autoComplete={isSignIn ? "current-password" : "new-password"}
              minLength={8}
              required
            />
            {!isSignIn && (
              <AuthField
                id="confirm"
                type="password"
                label="Repeat password"
                autoComplete="new-password"
                minLength={8}
                required
              />
            )}
            <button
              type="submit"
              disabled={busy}
              aria-busy={busy || undefined}
              className="mt-1.5 flex h-12 items-center justify-center gap-2 rounded-lg bg-primary text-base font-semibold text-on-primary transition-colors hover:bg-primary-container disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy && <Icon name="progress_activity" className="animate-spin" />}
              {isSignIn ? "Sign in" : "Create account"}
            </button>
          </form>
          <div className="flex flex-col gap-1.5 text-on-surface-variant">
            {isSignIn && <p>Forgot your password? Ask your admin.</p>}
            {(!isSignIn || signupAllowed) && (
              <p>
                {isSignIn ? "New here? " : "Already have an account? "}
                <Link
                  href={isSignIn ? "/sign-up" : "/sign-in"}
                  className="font-medium text-primary hover:text-primary-container"
                >
                  {isSignIn ? "Accept your invite" : "Sign in"}
                </Link>
              </p>
            )}
            <p>
              Companies are set up by us.{" "}
              <Link
                href="/pricing"
                className="font-medium text-primary hover:text-primary-container"
              >
                See pricing
              </Link>
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}
