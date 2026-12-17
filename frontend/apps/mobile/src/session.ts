import * as SecureStore from "expo-secure-store";
import { SessionManager, type StoredSession, type TokenStorage } from "@inhouse/auth";
import { configureApiClient } from "@inhouse/api-client";
import { API_URL } from "./config";

const KEY = "inhouse.session";

const storage: TokenStorage = {
  load: async () => {
    const raw = await SecureStore.getItemAsync(KEY);
    return raw ? (JSON.parse(raw) as StoredSession) : null;
  },
  save: (session) => SecureStore.setItemAsync(KEY, JSON.stringify(session)),
  clear: () => SecureStore.deleteItemAsync(KEY),
};

export const sessionManager = new SessionManager({ baseUrl: API_URL, storage });

/** Wire the generated API client to the session. `onExpired` runs when the session is gone. */
export function setupApiClient(onExpired: () => void): void {
  configureApiClient({
    baseUrl: API_URL,
    getAccessToken: () => sessionManager.getAccessToken(),
    refreshSession: async () => {
      const ok = await sessionManager.refresh();
      if (!ok && !sessionManager.signedIn) onExpired();
      return ok;
    },
  });
}
