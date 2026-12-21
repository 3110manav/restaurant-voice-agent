"use client";

/**
 * The order alarm: three sharp beeps, again every 1.4 seconds until it is stopped ("Urgent beeps", picked on
 * 22 Dec). Drawn with Web Audio, so there is no sound file to load and it starts at once.
 *
 * Browsers only play sound after the person has tapped or typed on the page once since it loaded. `unlock()` is
 * called on the first tap anywhere; until then `ready()` is false and the dashboard asks for that tap.
 */

const BEEP_HZ = 2000;
const LOOP_MS = 1400;

let ctx: AudioContext | null = null;
let timer: ReturnType<typeof setInterval> | null = null;

function context(): AudioContext | null {
  if (typeof window === "undefined") return null;
  if (!ctx) {
    const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    ctx = new Ctor();
  }
  return ctx;
}

/** Call from a tap or key press: lets the page play sound from then on. */
export async function unlock(): Promise<boolean> {
  const c = context();
  if (!c) return false;
  if (c.state === "suspended") {
    try {
      await c.resume();
    } catch {
      return false;
    }
  }
  return c.state === "running";
}

export function ready(): boolean {
  return ctx?.state === "running";
}

function beep(c: AudioContext, at: number) {
  const osc = c.createOscillator();
  const gain = c.createGain();
  osc.type = "square";
  osc.frequency.value = BEEP_HZ;
  gain.gain.setValueAtTime(0.0001, at);
  gain.gain.exponentialRampToValueAtTime(0.25, at + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.12);
  osc.connect(gain);
  gain.connect(c.destination);
  osc.start(at);
  osc.stop(at + 0.15);
}

function burst() {
  const c = context();
  if (!c || c.state !== "running") return;
  const t = c.currentTime + 0.02;
  for (let i = 0; i < 3; i++) beep(c, t + i * 0.18);
  // Android phones buzz along; iPhones ignore it.
  if (typeof navigator !== "undefined" && "vibrate" in navigator) navigator.vibrate?.([120, 60, 120, 60, 120]);
}

/** Start ringing (no-op if it already is). */
export function startAlarm() {
  if (timer) return;
  burst();
  timer = setInterval(burst, LOOP_MS);
}

export function stopAlarm() {
  if (timer) clearInterval(timer);
  timer = null;
}

/** One burst, for "Test sound". */
export function testBeep() {
  burst();
}
