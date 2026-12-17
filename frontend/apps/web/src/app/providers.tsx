"use client";

import { useRef } from "react";
import { Provider } from "react-redux";
import { configureApiClient } from "@inhouse/api-client";
import { makeStore, type AppStore } from "@inhouse/store";

// Same-origin proxy: it adds the bearer token from an HTTP-only cookie on the server.
configureApiClient({ baseUrl: "/api/proxy" });

export function Providers({ children }: { children: React.ReactNode }) {
  const store = useRef<AppStore>(undefined);
  store.current ??= makeStore();
  return <Provider store={store.current}>{children}</Provider>;
}
