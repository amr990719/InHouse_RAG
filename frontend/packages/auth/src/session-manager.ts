// Token handling for apps that send a bearer token themselves (mobile). It talks only to our
// backend's /auth endpoints. Web keeps tokens in HTTP-only cookies instead (see index.ts).

export interface SessionUser {
  id: string;
  email: string;
}

export interface StoredSession {
  accessToken: string;
  refreshToken: string;
  /** Epoch milliseconds. */
  expiresAt: number;
  user: SessionUser;
}

/** Secure storage: expo-secure-store on mobile. */
export interface TokenStorage {
  load(): Promise<StoredSession | null>;
  save(session: StoredSession): Promise<void>;
  clear(): Promise<void>;
}

export class SessionError extends Error {}

interface BackendAuthResponse {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: SessionUser;
}

const REFRESH_MARGIN_MS = 30_000;

export class SessionManager {
  private current: StoredSession | null = null;
  private refreshing: Promise<boolean> | null = null;

  constructor(
    private readonly opts: {
      /** Backend origin, e.g. http://localhost:8000 */
      baseUrl: string;
      storage: TokenStorage;
      fetch?: typeof fetch;
      now?: () => number;
    },
  ) {}

  private get fetch(): typeof fetch {
    return this.opts.fetch ?? fetch;
  }

  private now(): number {
    return (this.opts.now ?? Date.now)();
  }

  private async post(path: string, body: unknown, accessToken?: string): Promise<Response> {
    const headers: Record<string, string> = { "content-type": "application/json" };
    if (accessToken) headers.authorization = `Bearer ${accessToken}`;
    return this.fetch(`${this.opts.baseUrl}/api/v1/auth/${path}`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
  }

  private async store(r: BackendAuthResponse): Promise<SessionUser> {
    this.current = {
      accessToken: r.access_token,
      refreshToken: r.refresh_token,
      expiresAt: this.now() + r.expires_in * 1000,
      user: r.user,
    };
    await this.opts.storage.save(this.current);
    return r.user;
  }

  get signedIn(): boolean {
    return this.current !== null;
  }

  /** Loads a saved session at app start. Returns the user, or null when signed out. */
  async restore(): Promise<SessionUser | null> {
    this.current = await this.opts.storage.load();
    return this.current?.user ?? null;
  }

  async signIn(email: string, password: string): Promise<SessionUser> {
    return this.authenticate("sign-in", email, password);
  }

  async signUp(email: string, password: string): Promise<SessionUser> {
    return this.authenticate("sign-up", email, password);
  }

  private async authenticate(path: string, email: string, password: string): Promise<SessionUser> {
    const res = await this.post(path, { email, password });
    if (!res.ok) throw new SessionError(await detail(res));
    return this.store((await res.json()) as BackendAuthResponse);
  }

  async signOut(): Promise<void> {
    const token = this.current?.accessToken;
    this.current = null;
    await this.opts.storage.clear();
    if (token) await this.post("sign-out", {}, token).catch(() => undefined);
  }

  /** A valid access token, renewed first if it is about to expire. Null when signed out. */
  async getAccessToken(): Promise<string | null> {
    if (!this.current) return null;
    if (this.current.expiresAt - this.now() < REFRESH_MARGIN_MS && !(await this.refresh())) {
      return null;
    }
    return this.current?.accessToken ?? null;
  }

  /** Renews the session. Parallel callers share one request (refresh tokens rotate). */
  refresh(): Promise<boolean> {
    this.refreshing ??= this.doRefresh().finally(() => {
      this.refreshing = null;
    });
    return this.refreshing;
  }

  private async doRefresh(): Promise<boolean> {
    if (!this.current) return false;
    const res = await this.post("refresh", { refresh_token: this.current.refreshToken }).catch(
      () => null,
    );
    if (res === null) return false; // offline: keep the session and try again later
    if (!res.ok) {
      this.current = null;
      await this.opts.storage.clear();
      return false;
    }
    await this.store((await res.json()) as BackendAuthResponse);
    return true;
  }
}

async function detail(res: Response): Promise<string> {
  const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
  return typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.";
}
