// Session handling shared by web and mobile. Talks to nothing itself: the apps call our backend's
// /auth endpoints and use these helpers to keep the resulting tokens.

export const ACCESS_COOKIE = "ih_access";
export const REFRESH_COOKIE = "ih_refresh";
const REFRESH_MAX_AGE_SECONDS = 60 * 60 * 24 * 30;

/** Shape returned by the backend's /auth endpoints. */
export interface BackendSession {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: { id: string; email: string };
}

export interface CookieOptions {
  httpOnly: boolean;
  secure: boolean;
  sameSite: "lax";
  path: string;
  maxAge: number;
}

/** Minimal cookie jar; Next.js `cookies()` satisfies it after a small adapter. */
export interface CookieJar {
  get(name: string): string | undefined;
  set(name: string, value: string, options: CookieOptions): void;
  delete(name: string): void;
}

export function writeSession(jar: CookieJar, s: BackendSession, secure: boolean): void {
  const base = { httpOnly: true, secure, sameSite: "lax", path: "/" } as const;
  // The access cookie expires with the token, so a missing cookie means "refresh needed".
  jar.set(ACCESS_COOKIE, s.access_token, { ...base, maxAge: Math.max(s.expires_in - 30, 1) });
  jar.set(REFRESH_COOKIE, s.refresh_token, { ...base, maxAge: REFRESH_MAX_AGE_SECONDS });
}

export function readTokens(jar: CookieJar): { accessToken?: string; refreshToken?: string } {
  return { accessToken: jar.get(ACCESS_COOKIE), refreshToken: jar.get(REFRESH_COOKIE) };
}

export function clearSession(jar: CookieJar): void {
  jar.delete(ACCESS_COOKIE);
  jar.delete(REFRESH_COOKIE);
}

export * from "./session-manager";
