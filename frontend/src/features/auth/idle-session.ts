/** Pure timing rules for the inactivity sign-out (see session-guard.tsx). */

const MINUTE = 60_000;

export type IdlePhase = "active" | "warning" | "expired";

/** How long before sign-out the warning shows: 5 min, less for short timeouts. */
export function warningMs(idleMs: number): number {
  return Math.min(5 * MINUTE, idleMs / 2);
}

/** Least time between two heartbeats, however busy the user is. */
export function heartbeatGapMs(idleMs: number): number {
  return Math.min(MINUTE, idleMs / 4);
}

export function idlePhase(now: number, lastActivity: number, idleMs: number): IdlePhase {
  const left = lastActivity + idleMs - now;
  if (left <= 0) return "expired";
  return left <= warningMs(idleMs) ? "warning" : "active";
}

/** 299_500 -> "5:00" */
export function formatCountdown(ms: number): string {
  const total = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/** Warning for the hard maximum. Names the clock time too, because the message
 *  stays on screen while the minutes run down. */
export function sessionEndMessage(now: number, endsAt: number): string {
  const minutes = Math.max(1, Math.round((endsAt - now) / MINUTE));
  const time = new Date(endsAt).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
  return `Your session ends in ${minutes} ${minutes === 1 ? "minute" : "minutes"} (at ${time}). Save your work now.`;
}