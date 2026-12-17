import { createApi, fetchBaseQuery } from "@reduxjs/toolkit/query/react";
import type { BaseQueryFn, FetchArgs, FetchBaseQueryError } from "@reduxjs/toolkit/query";

export interface ApiClientConfig {
  /** Backend origin (mobile) or a same-origin proxy path (web). */
  baseUrl: string;
  /** Mobile sends a bearer token. Web leaves this out: its server proxy adds it from a cookie. */
  getAccessToken?: () => Promise<string | null>;
  /** Called on a 401. Return true if the session was renewed, then the request is retried once. */
  refreshSession?: () => Promise<boolean>;
}

let config: ApiClientConfig = { baseUrl: "" };

export const getApiClientConfig = (): ApiClientConfig => config;

/** Call once at app start, before the first request. */
export function configureApiClient(next: ApiClientConfig): void {
  config = next;
}

const baseQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = async (
  args,
  api,
  extra,
) => {
  const run = () =>
    fetchBaseQuery({
      baseUrl: config.baseUrl,
      prepareHeaders: async (headers) => {
        const token = await config.getAccessToken?.();
        if (token) headers.set("authorization", `Bearer ${token}`);
        return headers;
      },
    })(args, api, extra);

  const result = await run();
  if (result.error?.status === 401 && (await config.refreshSession?.())) return run();
  return result;
};

// Endpoints are injected by ./generated.ts (generated from the backend OpenAPI schema).
export const emptyApi = createApi({ baseQuery, endpoints: () => ({}) });
