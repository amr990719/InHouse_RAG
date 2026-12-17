import { readTokens } from "@inhouse/auth";
import { backendFetch, cookieJar, isSameOrigin, refreshSession } from "@/server/backend";

/**
 * Forwards API calls to the backend and adds the bearer token from the session cookie.
 * Streams the response body through, so SSE chat works. /auth/* and /billing/webhook are not reachable from here.
 */
async function forward(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: full } = await ctx.params;
  // Paths are the OpenAPI paths (/api/v1/...), same as the backend, so web and mobile share a client.
  const path = full.slice(2);
  const valid = full[0] === "api" && full[1] === "v1" && path.length > 0;
  if (
    !valid ||
    path[0] === "auth" ||
    (path[0] === "billing" && path[1] === "webhook") ||
    path.some((p) => p === ".." || p === "." || p.includes("/"))
  ) {
    return Response.json({ detail: "Not found." }, { status: 404 });
  }
  if (req.method !== "GET" && !isSameOrigin(req)) {
    return Response.json({ detail: "Forbidden." }, { status: 403 });
  }

  // The pricing page is public: GET /plans and GET /quote are the only calls forwarded without a session.
  if (req.method === "GET" && path.length === 1 && (path[0] === "plans" || path[0] === "quote")) {
    const res = await backendFetch(path[0] + new URL(req.url).search, {
      method: "GET",
      headers: new Headers(),
    });
    return new Response(res.body, {
      status: res.status,
      headers: { "cache-control": "no-store", "content-type": "application/json" },
    });
  }

  const jar = await cookieJar();
  let token = readTokens(jar).accessToken ?? (await refreshSession(jar));
  if (!token) return Response.json({ detail: "Not signed in." }, { status: 401 });

  const url = new URL(req.url);
  const body = req.method === "GET" || req.method === "HEAD" ? undefined : await req.arrayBuffer();
  const send = (bearer: string) => {
    const headers = new Headers({ authorization: `Bearer ${bearer}` });
    for (const h of ["content-type", "accept"]) {
      const v = req.headers.get(h);
      if (v) headers.set(h, v);
    }
    return backendFetch(path.join("/") + url.search, { method: req.method, headers, body });
  };

  let res = await send(token);
  if (res.status === 401) {
    token = await refreshSession(jar);
    if (token) res = await send(token);
  }

  const headers = new Headers({ "cache-control": "no-store" });
  const type = res.headers.get("content-type");
  if (type) headers.set("content-type", type);
  return new Response(res.body, { status: res.status, headers });
}

export { forward as GET, forward as POST, forward as PATCH, forward as PUT, forward as DELETE };
