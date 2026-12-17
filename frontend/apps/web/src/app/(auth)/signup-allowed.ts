import { backendFetch } from "@/server/backend";

/** Plain fetch of the unauthenticated GET /auth/config; closed on any failure. */
export async function signupAllowed(): Promise<boolean> {
  try {
    const res = await backendFetch("auth/config");
    return res.ok && ((await res.json()) as { allow_signup?: boolean }).allow_signup === true;
  } catch {
    return false;
  }
}
