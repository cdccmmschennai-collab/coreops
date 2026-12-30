"use client";

import * as React from "react";
import { toast } from "sonner";

import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { getLastActivity, setLastActivity } from "@/lib/auth-storage";
import { endSession, handleUnauthorized } from "@/lib/query-client";

import { authApi } from "./api";
import { formatCountdown, heartbeatGapMs, idlePhase, sessionEndMessage } from "./idle-session";

const ACTIVITY_EVENTS = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"] as const;
const DEFAULT_GAP_MS = 60_000;
const HARD_LIMIT_WARNING_MS = 5 * 60_000;

/**
 * Inactivity sign-out. The server owns the countdown; this reports real user
 * input to it, warns before it runs out, and leaves the page when it does.
 * Mounted only inside the authenticated shell.
 */
export function SessionGuard() {
  const [msLeft, setMsLeft] = React.useState<number | null>(null);
  const [extending, setExtending] = React.useState(false);
  const beatRef = React.useRef<() => Promise<void>>(async () => {});

  React.useEffect(() => {
    let stopped = false;
    let idleMs: number | null = null; // unknown until the first heartbeat answers
    let hardDeadline = Infinity;
    let hardWarned = false;
    let lastAttempt = 0;

    const tick = () => {
      if (stopped || idleMs === null) return;
      const now = Date.now();
      const last = getLastActivity();
      const phase = idlePhase(now, last, idleMs);
      if (phase === "expired") {
        stopped = true;
        endSession({ idle: true });
        return;
      }
      setMsLeft(phase === "warning" ? last + idleMs - now : null);

      if (!hardWarned && hardDeadline - now <= HARD_LIMIT_WARNING_MS) {
        hardWarned = true;
        toast.warning(sessionEndMessage(now, hardDeadline), {
          duration: Infinity,
          position: "top-center",
        });
      }
    };

    const beat = async () => {
      const sentAt = Date.now();
      lastAttempt = sentAt;
      try {
        const session = await authApi.heartbeat();
        if (stopped) return;
        idleMs = session.idle_timeout_seconds * 1000;
        hardDeadline = Date.now() + session.expires_in * 1000;
        setLastActivity(Math.max(sentAt, getLastActivity()));
        tick();
      } catch (error) {
        // Anything but a 401 (e.g. a network drop) is retried on later activity.
        if (!stopped) handleUnauthorized(error);
      }
    };
    beatRef.current = beat;

    const onActivity = () => {
      const now = Date.now();
      // Once the warning is up, only its button extends the session.
      if (idleMs !== null && idlePhase(now, getLastActivity(), idleMs) !== "active") return;
      const gap = idleMs === null ? DEFAULT_GAP_MS : heartbeatGapMs(idleMs);
      if (now - lastAttempt >= gap) void beat();
    };

    void beat(); // opening or reloading the app counts as activity
    const timer = window.setInterval(tick, 1000);
    // Capture phase: components that stop propagation must still count.
    const options = { capture: true, passive: true };
    ACTIVITY_EVENTS.forEach((e) => window.addEventListener(e, onActivity, options));

    return () => {
      stopped = true;
      window.clearInterval(timer);
      ACTIVITY_EVENTS.forEach((e) => window.removeEventListener(e, onActivity, options));
    };
  }, []);

  const stay = async () => {
    setExtending(true);
    await beatRef.current();
    setExtending(false);
  };

  return (
    <AlertDialog open={msLeft !== null}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Are you still there?</AlertDialogTitle>
          <AlertDialogDescription>
            You will be signed out in {formatCountdown(msLeft ?? 0)} because of inactivity. Any
            unsaved changes will be lost.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button onClick={stay} loading={extending}>
            Stay signed in
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
