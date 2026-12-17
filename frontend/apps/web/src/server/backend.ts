import "server-only";
import { cookies } from "next/headers";
import {
  clearSession,
  readTokens,
  writeSession,
  type BackendSession,
  type CookieJar,
} from "@inhouse/auth";

/** Server-only. The browser never sees this URL or any backend token. */
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
/** Secure cookies need https. Set COOKIE_SECURE=false to run a production build over http locally. */
export const SECURE_COOKIES =
  (process.env.COOKIE_SECURE ?? String(process.env.NODE_ENV === "production")) === "true";

export function backendFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${BACKEND_URL}/api/v1/${path}`, { ...init, cache: "no-store" });
}

export async function cookieJar(): Promise<CookieJar> {
  const store = await cookies();
  return {
    get: (name) => store.get(name)?.value,
    set: (name, value, options) => void store.set(name, value, options),
    delete: (name) => void store.delete(name),
  };
}

/** Trades the refresh cookie for new tokens. Returns the new access token, or null. */
export async function refreshSession(jar: CookieJar): Promise<string | null> {
  const { refreshToken } = readTokens(jar);
  if (!refreshToken) return null;
  const res = await backendFetch("auth/refresh", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!res.ok) {
    clearSession(jar);
    return null;
  }
  const session = (await res.json()) as BackendSession;
  writeSession(jar, session, SECURE_COOKIES);
  return session.access_token;
}

/** Rejects cross-site writes; SameSite=Lax cookies already block most of them. */
export function isSameOrigin(req: Request): boolean {
  const origin = req.headers.get("origin");
  return !origin || new URL(origin).host === req.headers.get("host");
}
