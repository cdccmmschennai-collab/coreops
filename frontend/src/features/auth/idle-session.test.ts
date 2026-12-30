import assert from "node:assert/strict";
import { test } from "node:test";

import {
  formatCountdown,
  heartbeatGapMs,
  idlePhase,
  sessionEndMessage,
  warningMs,
} from "./idle-session.ts";

const MIN = 60_000;
const IDLE = 120 * MIN;

test("a 2 hour timeout warns for the last 5 minutes, then expires", () => {
  assert.equal(idlePhase(0, 0, IDLE), "active");
  assert.equal(idlePhase(115 * MIN - 1, 0, IDLE), "active");
  assert.equal(idlePhase(115 * MIN, 0, IDLE), "warning");
  assert.equal(idlePhase(120 * MIN - 1, 0, IDLE), "warning");
  assert.equal(idlePhase(120 * MIN, 0, IDLE), "expired");
});

test("activity moves the deadline", () => {
  assert.equal(idlePhase(120 * MIN, 60 * MIN, IDLE), "active");
});

test("a short timeout still has an active phase and a heartbeat inside it", () => {
  const idle = 2 * MIN;
  assert.equal(idlePhase(0, 0, idle), "active");
  assert.ok(heartbeatGapMs(idle) < idle - warningMs(idle));
});

test("countdown is shown as m:ss and never goes negative", () => {
  assert.equal(formatCountdown(299_500), "5:00");
  assert.equal(formatCountdown(61_000), "1:01");
  assert.equal(formatCountdown(-1), "0:00");
});

test("the session-end message gives the minutes left and the clock time", () => {
  const end = new Date(2026, 11, 30, 19, 0).getTime();
  const text = (left: number) => sessionEndMessage(end - left, end).replace(/\s/g, " ");
  assert.equal(text(5 * MIN), "Your session ends in 5 minutes (at 7:00 PM). Save your work now.");
  assert.equal(text(20_000), "Your session ends in 1 minute (at 7:00 PM). Save your work now.");
});