/** Simple password sign-in (APP_PASSWORD on the backend). Supabase sign-in, when configured, takes precedence. */
export type AuthMode = "none" | "password" | "supabase";

const KEY = "aoi_session";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(KEY);
  if (!raw) return null;
  try {
    const { token, exp } = JSON.parse(raw) as { token: string; exp: number };
    if (exp * 1000 < Date.now()) { window.localStorage.removeItem(KEY); return null; }
    return token;
  } catch { return null; }
}

export function setToken(token: string, exp: number) {
  window.localStorage.setItem(KEY, JSON.stringify({ token, exp }));
}

export function clearToken() {
  window.localStorage.removeItem(KEY);
}

let modePromise: Promise<AuthMode> | null = null;
export function getAuthMode(): Promise<AuthMode> {
  modePromise ??= fetch("/api/auth/mode", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : { mode: "none" }))
    .then((d: { mode: AuthMode }) => d.mode)
    .catch(() => { modePromise = null; return "none" as AuthMode; });
  return modePromise;
}
