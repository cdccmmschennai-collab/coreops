/**
 * Token persistence (FD-1: in-memory + localStorage for v1).
 * Hardening to httpOnly cookie + CSRF is tracked as frontend backlog.
 */
const TOKEN_KEY = "wms.token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
}

/**
 * When the server last restarted the idle countdown (ms). In localStorage, so
 * working in one tab keeps every other tab signed in.
 */
const ACTIVITY_KEY = "wms.lastActivity";

export function getLastActivity(): number {
  return Number(window.localStorage.getItem(ACTIVITY_KEY)) || 0;
}

export function setLastActivity(at: number): void {
  window.localStorage.setItem(ACTIVITY_KEY, String(at));
}

/** One-time flag telling the login page to explain an inactivity sign-out. */
const IDLE_NOTICE_KEY = "wms.idleSignOut";

export function setIdleNotice(): void {
  window.sessionStorage.setItem(IDLE_NOTICE_KEY, "1");
}

export function takeIdleNotice(): boolean {
  const found = window.sessionStorage.getItem(IDLE_NOTICE_KEY) === "1";
  window.sessionStorage.removeItem(IDLE_NOTICE_KEY);
  return found;
}
