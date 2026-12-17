import { NextResponse, type NextRequest } from "next/server";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@inhouse/auth";

const AUTH_PAGES = ["/sign-in", "/sign-up"];
const PUBLIC_PAGES = ["/", "/pricing", ...AUTH_PAGES];

/** Page gate only: the backend still verifies every token. */
export function proxy(req: NextRequest) {
  const signedIn = req.cookies.has(ACCESS_COOKIE) || req.cookies.has(REFRESH_COOKIE);
  const path = req.nextUrl.pathname;
  if (!signedIn && !PUBLIC_PAGES.includes(path)) {
    return NextResponse.redirect(new URL("/sign-in", req.url));
  }
  if (signedIn && (AUTH_PAGES.includes(path) || path === "/"))
    return NextResponse.redirect(new URL("/library", req.url));
  return NextResponse.next();
}

export const config = { matcher: ["/((?!api|_next|.*\\..*).*)"] };
