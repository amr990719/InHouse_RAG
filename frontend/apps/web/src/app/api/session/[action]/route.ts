import { clearSession, readTokens, writeSession, type BackendSession } from "@inhouse/auth";
import { backendFetch, cookieJar, isSameOrigin, SECURE_COOKIES } from "@/server/backend";
import { signupAllowed } from "@/app/(auth)/signup-allowed";

/** Sign-in, sign-up and sign-out. Tokens go into HTTP-only cookies and never reach page scripts. */
export async function POST(req: Request, ctx: { params: Promise<{ action: string }> }) {
  if (!isSameOrigin(req)) return Response.json({ detail: "Forbidden." }, { status: 403 });
  const { action } = await ctx.params;
  const jar = await cookieJar();

  if (action === "sign-up" && !(await signupAllowed())) {
    return Response.json(
      { detail: "Accounts are created by your administrator." },
      { status: 403 },
    );
  }

  if (action === "sign-in" || action === "sign-up") {
    const res = await backendFetch(`auth/${action}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: await req.text(),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
      const detail = typeof body.detail === "string" ? body.detail : "Request failed.";
      return Response.json({ detail }, { status: res.status });
    }
    const session = (await res.json()) as BackendSession;
    writeSession(jar, session, SECURE_COOKIES);
    return Response.json({ user: session.user });
  }

  if (action === "sign-out") {
    const { accessToken } = readTokens(jar);
    if (accessToken) {
      await backendFetch("auth/sign-out", {
        method: "POST",
        headers: { authorization: `Bearer ${accessToken}` },
      }).catch(() => undefined);
    }
    clearSession(jar);
    return new Response(null, { status: 204 });
  }

  return Response.json({ detail: "Not found." }, { status: 404 });
}
