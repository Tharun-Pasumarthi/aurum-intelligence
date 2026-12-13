/** Minimal Supabase Auth REST client using the public publishable key and user JWTs. */

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL ?? "").replace(/\/+$/, "");
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ?? "";

const STORAGE_KEY = "aurum_supabase_session";

export interface SupabaseSession {
  access_token: string;
  email: string;
  expires_at: number;
}

export function isSupabaseAuthConfigured(): boolean {
  return Boolean(SUPABASE_URL && SUPABASE_KEY);
}

export function getStoredSession(): SupabaseSession | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SupabaseSession;
    if (!parsed.access_token || (parsed.expires_at && Date.now() / 1000 > parsed.expires_at - 30)) {
      sessionStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function getAccessToken(): string | null {
  return getStoredSession()?.access_token ?? null;
}

export function signOutSupabase(): void {
  sessionStorage.removeItem(STORAGE_KEY);
}

async function authRequest(path: string, body: Record<string, unknown>): Promise<SupabaseSession> {
  if (!isSupabaseAuthConfigured()) {
    throw new Error("Supabase URL or publishable key is missing in frontend environment.");
  }
  const resp = await fetch(`${SUPABASE_URL}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      apikey: SUPABASE_KEY,
    },
    body: JSON.stringify(body),
  });
  const data = (await resp.json()) as {
    access_token?: string;
    expires_at?: number;
    user?: { email?: string };
    msg?: string;
    error_description?: string;
  };
  if (!resp.ok) {
    throw new Error(data.error_description || data.msg || `Auth HTTP ${resp.status}`);
  }
  if (!data.access_token) {
    throw new Error("Check your email to confirm sign-up before signing in.");
  }
  const session: SupabaseSession = {
    access_token: data.access_token,
    email: data.user?.email ?? String(body.email ?? ""),
    expires_at: data.expires_at ?? Math.floor(Date.now() / 1000) + 3600,
  };
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  return session;
}

export function signInWithPassword(email: string, password: string): Promise<SupabaseSession> {
  return authRequest("/auth/v1/token?grant_type=password", { email, password });
}

export function signUpWithPassword(email: string, password: string): Promise<SupabaseSession> {
  return authRequest("/auth/v1/signup", { email, password });
}
