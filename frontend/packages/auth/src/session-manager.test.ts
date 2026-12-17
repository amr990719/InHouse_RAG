import { describe, expect, it, vi } from "vitest";
import {
  SessionManager,
  SessionError,
  type StoredSession,
  type TokenStorage,
} from "./session-manager";

function setup(opts: { now?: () => number } = {}) {
  let saved: StoredSession | null = null;
  const storage: TokenStorage = {
    load: async () => saved,
    save: async (s) => void (saved = s),
    clear: async () => void (saved = null),
  };
  const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
  const auth = (n: number) => ({
    access_token: `a${n}`,
    refresh_token: `r${n}`,
    expires_in: 3600,
    user: { id: "u1", email: "x@y.z" },
  });
  let n = 0;
  const fetchMock = vi.fn(async (url: string) => {
    if (url.endsWith("/sign-in") || url.endsWith("/refresh")) return reply(200, auth(++n));
    return reply(204, {});
  });
  const manager = new SessionManager({
    baseUrl: "http://api.test",
    storage,
    fetch: fetchMock as unknown as typeof fetch,
    ...opts,
  });
  return { manager, fetchMock, saved: () => saved, reply };
}

describe("SessionManager", () => {
  it("signs in, stores the session and restores it", async () => {
    const { manager, saved } = setup();
    await manager.signIn("x@y.z", "password1");
    expect(saved()?.accessToken).toBe("a1");
    const again = new SessionManager({
      baseUrl: "",
      storage: { load: async () => saved(), save: async () => {}, clear: async () => {} },
    });
    expect((await again.restore())?.email).toBe("x@y.z");
  });

  it("shows the backend message when sign-in fails", async () => {
    const { manager, fetchMock, reply } = setup();
    fetchMock.mockResolvedValueOnce(reply(401, { detail: "Invalid email or password." }));
    await expect(manager.signIn("x@y.z", "bad")).rejects.toThrow(
      new SessionError("Invalid email or password."),
    );
  });

  it("renews a token that is about to expire, once for parallel callers", async () => {
    let t = 0;
    const { manager, fetchMock } = setup({ now: () => t });
    await manager.signIn("x@y.z", "password1");
    t = 3600 * 1000 - 10_000; // inside the 30s margin
    const tokens = await Promise.all([manager.getAccessToken(), manager.getAccessToken()]);
    expect(tokens).toEqual(["a2", "a2"]);
    expect(fetchMock.mock.calls.filter(([u]) => String(u).endsWith("/refresh"))).toHaveLength(1);
  });

  it("signs out locally when the refresh token is rejected", async () => {
    let t = 0;
    const { manager, fetchMock, reply, saved } = setup({ now: () => t });
    await manager.signIn("x@y.z", "password1");
    t = 3600 * 1000;
    fetchMock.mockResolvedValueOnce(reply(401, { detail: "Invalid refresh token." }));
    expect(await manager.getAccessToken()).toBeNull();
    expect(saved()).toBeNull();
  });

  it("clears storage on sign-out even if the server is unreachable", async () => {
    const { manager, fetchMock, saved } = setup();
    await manager.signIn("x@y.z", "password1");
    fetchMock.mockRejectedValueOnce(new Error("offline"));
    await manager.signOut();
    expect(saved()).toBeNull();
  });
});
