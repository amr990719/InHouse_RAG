import { describe, expect, it } from "vitest";
import {
  ACCESS_COOKIE,
  REFRESH_COOKIE,
  clearSession,
  readTokens,
  writeSession,
  type CookieJar,
  type CookieOptions,
} from "./index";

function memoryJar() {
  const values = new Map<string, string>();
  const options = new Map<string, CookieOptions>();
  const jar: CookieJar = {
    get: (n) => values.get(n),
    set: (n, v, o) => (values.set(n, v), options.set(n, o), undefined),
    delete: (n) => (values.delete(n), undefined),
  };
  return { jar, options };
}

const session = {
  access_token: "a",
  refresh_token: "r",
  expires_in: 3600,
  user: { id: "1", email: "x@y.z" },
};

describe("session cookies", () => {
  it("stores both tokens as httpOnly cookies and reads them back", () => {
    const { jar, options } = memoryJar();
    writeSession(jar, session, true);
    expect(readTokens(jar)).toEqual({ accessToken: "a", refreshToken: "r" });
    for (const name of [ACCESS_COOKIE, REFRESH_COOKIE]) {
      expect(options.get(name)).toMatchObject({ httpOnly: true, secure: true, sameSite: "lax" });
    }
    expect(options.get(ACCESS_COOKIE)?.maxAge).toBeLessThan(3600);
  });

  it("clears both", () => {
    const { jar } = memoryJar();
    writeSession(jar, session, false);
    clearSession(jar);
    expect(readTokens(jar)).toEqual({ accessToken: undefined, refreshToken: undefined });
  });
});
