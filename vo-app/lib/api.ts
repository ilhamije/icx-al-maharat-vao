// The access token lives in memory only. The refresh token is an httpOnly cookie the browser
// sends to /auth by itself, so scripts on the page can never read it.

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

let accessToken: string | null = null;
let refreshing: Promise<string | null> | null = null;
// True when the last refresh failed because the server could not be reached (or answered 5xx), not because the session ended.
let lastRefreshOffline = false;

export function refreshWasOffline() {
  return lastRefreshOffline;
}

export function setAccessToken(t: string | null) {
  accessToken = t;
}

export type Me = {
  id: string;
  email: string;
  full_name: string;
  role: "owner" | "management" | "reviewer" | "auditor" | "icx_admin" | "staff";
  language: "ar" | "en";
  theme: "calm" | "cyber" | "pixel";
  capabilities: string[];
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// One refresh at a time per page: React strict mode and parallel requests would otherwise
// send the same refresh cookie twice.
export function refreshAccess(): Promise<string | null> {
  if (!refreshing) {
    refreshing = fetch(`${API}/auth/refresh`, { method: "POST", credentials: "include" })
      .then(async (r) => {
        lastRefreshOffline = r.status >= 500;
        if (!r.ok) return null;
        const body = (await r.json()) as { access_token: string };
        accessToken = body.access_token;
        return accessToken;
      })
      .catch(() => {
        lastRefreshOffline = true;
        return null;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

export async function apiFetch(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(`${API}${path}`, { ...init, headers, credentials: "include" });
  if (res.status === 401 && retry && !path.startsWith("/auth/")) {
    if (await refreshAccess()) return apiFetch(path, init, false);
  }
  return res;
}

export async function login(email: string, password: string): Promise<void> {
  const res = await fetch(`${API}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new ApiError(res.status, "login failed");
  accessToken = ((await res.json()) as { access_token: string }).access_token;
}

export async function logout(): Promise<void> {
  try {
    await fetch(`${API}/auth/logout`, { method: "POST", credentials: "include" });
  } finally {
    accessToken = null;
  }
}

export async function fetchMe(): Promise<Me | null> {
  const res = await apiFetch("/me");
  return res.ok ? ((await res.json()) as Me) : null;
}
