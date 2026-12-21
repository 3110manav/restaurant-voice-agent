"use client";

import { BellRing, Clock, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { usePolling } from "@/components/owner/activity-tabs";
import { Button } from "@/components/ui/button";
import { startAlarm, stopAlarm, testBeep, unlock } from "@/lib/alarm-sound";
import { fetchCallsBoard, moveOrder, snoozeOrderAlarm, type BoardOrder, type CallsBoard } from "@/lib/owner-api";
import { formatPrice } from "@/lib/utils";

/**
 * The kitchen's alarm, on every tab of the dashboard, for orders no POS is handling (a POS rings on its own):
 *
 *  - a new order rings until it is accepted (with a prep time) or cancelled;
 *  - an accepted order rings again when its prep time is up, until it is marked ready or snoozed for 5 minutes,
 *    and again after each snooze. The snooze is kept on the order, so every phone and screen follows it.
 *
 * It rings while the dashboard is open and the screen is on (kept on while orders are in the kitchen). A phone with
 * the app closed or locked gets a notification instead; browsers don't let a web page ring in the background.
 */

const PREP_MINUTES = [15, 20, 30, 45, 60];
// Older orders still waiting are test orders or forgotten ones: they stay on the board but don't ring forever.
const NEW_ORDER_RINGS_FOR_MS = 3 * 60 * 60 * 1000;
const READY_RINGS_FOR_MS = 6 * 60 * 60 * 1000;
const SOUND_KEY = "sarthi.alarm.sound";

function readSoundPref(): boolean {
  try {
    return localStorage.getItem(SOUND_KEY) !== "off";
  } catch {
    return true;
  }
}

function itemsLabel(order: BoardOrder): string {
  const count = order.items.reduce((n, l) => n + l.quantity, 0);
  return `${count} item${count === 1 ? "" : "s"}`;
}

function minutesLate(iso: string, now: number): string {
  const m = Math.floor((now - Date.parse(iso)) / 60000);
  return m < 1 ? "due now" : `${m} min over`;
}

export function OrderAlarm({ restaurantId, onOpenBoard }: { restaurantId: string; onOpenBoard: () => void }) {
  const load = useCallback(() => fetchCallsBoard(restaurantId), [restaurantId]);
  const { data, refresh } = usePolling<CallsBoard>(load);
  const [now, setNow] = useState(() => Date.now());
  const [soundOn, setSoundOn] = useState(readSoundPref);
  const [unlocked, setUnlocked] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [accepting, setAccepting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // The prep timer runs out between polls: look at the clock every second.
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  // Sound needs one tap on the page after each load: take the first one anywhere.
  useEffect(() => {
    const onGesture = () => void unlock().then(setUnlocked);
    window.addEventListener("pointerdown", onGesture);
    window.addEventListener("keydown", onGesture);
    void unlock().then(setUnlocked); // allowed straight away when the browser remembers this site
    return () => {
      window.removeEventListener("pointerdown", onGesture);
      window.removeEventListener("keydown", onGesture);
    };
  }, []);

  const orders = useMemo(() => (data?.orders ?? []).filter((o) => o.channel !== "table"), [data]);
  const incoming = orders.filter(
    (o) => o.next_steps?.includes("accepted") && now - Date.parse(o.created_at) < NEW_ORDER_RINGS_FOR_MS
  );
  const due = orders.filter((o) => {
    if (!o.ready_at) return false;
    const at = Date.parse(o.ready_at);
    return at <= now && now - at < READY_RINGS_FOR_MS;
  });
  const inKitchen = orders.some((o) => o.ready_at);
  const ringing = incoming.length + due.length > 0;

  useEffect(() => {
    if (ringing && soundOn && unlocked) startAlarm();
    else stopAlarm();
  }, [ringing, soundOn, unlocked]);
  useEffect(() => () => stopAlarm(), []);

  // The tab's title flashes, for a dashboard left in a background tab.
  useEffect(() => {
    if (!ringing) return;
    const base = document.title;
    const alert = incoming.length ? `(${incoming.length}) New order` : "Food ready?";
    let on = false;
    const id = setInterval(() => {
      on = !on;
      document.title = on ? alert : base;
    }, 1000);
    return () => {
      clearInterval(id);
      document.title = base;
    };
  }, [ringing, incoming.length]);

  // Keep the screen on while there is something to ring for, so a phone or tablet on the counter doesn't sleep.
  useEffect(() => {
    if (!(ringing || inKitchen) || !("wakeLock" in navigator)) return;
    let lock: WakeLockSentinel | null = null;
    let cancelled = false;
    const take = () =>
      navigator.wakeLock
        .request("screen")
        .then((l) => (cancelled ? void l.release() : (lock = l)))
        .catch(() => undefined);
    void take();
    const onVisible = () => document.visibilityState === "visible" && void take();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisible);
      void lock?.release();
    };
  }, [ringing, inKitchen]);

  async function act(order: BoardOrder, run: () => Promise<unknown>) {
    setBusy(order.id);
    setError(null);
    try {
      await run();
      setAccepting(null);
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function toggleSound() {
    const next = !soundOn;
    setSoundOn(next);
    try {
      localStorage.setItem(SOUND_KEY, next ? "on" : "off");
    } catch {
      /* private mode: the choice lasts until the page reloads */
    }
    if (next) void unlock().then((ok) => (setUnlocked(ok), ok && testBeep()));
  }

  if (!ringing && (unlocked || !inKitchen) && soundOn) return null;

  return (
    <div className="flex flex-col gap-2" role="alert" aria-live="assertive">
      {!unlocked && soundOn && (ringing || inKitchen) && (
        <button
          type="button"
          onClick={() => void unlock().then(setUnlocked)}
          className="flex cursor-pointer items-center gap-2 rounded-[14px] border border-amber-300 bg-amber-50 px-4 py-3 text-left text-sm font-medium text-amber-900"
        >
          <Volume2 className="size-4 shrink-0" aria-hidden />
          Tap here to turn on the order alarm sound. Browsers need one tap after the page opens.
        </button>
      )}

      {incoming.map((o) => (
        <div key={o.id} className="flex flex-col gap-2 rounded-[14px] bg-red-600 px-4 py-3 text-white sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <BellRing className="mt-0.5 size-5 shrink-0 animate-bounce" aria-hidden />
            <div className="min-w-0">
              <p className="font-semibold">
                New {o.fulfilment === "pickup" ? "pickup" : "delivery"} order{o.payment_ref ? ` · ${o.payment_ref}` : ""}
              </p>
              <p className="truncate text-sm text-white/85">
                {o.customer.name ?? "Guest"} · {itemsLabel(o)} · {formatPrice(o.total)}
              </p>
            </div>
          </div>
          {accepting === o.id ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-white/85">Ready in</span>
              {PREP_MINUTES.map((m) => (
                <Button key={m} size="sm" variant="secondary" disabled={busy === o.id}
                  onClick={() => act(o, () => moveOrder(restaurantId, o.id, { step: "accepted", prep_minutes: m }))}>
                  {m} min
                </Button>
              ))}
              <Button size="sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => setAccepting(null)}>
                Back
              </Button>
            </div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              <Button size="sm" variant="secondary" disabled={busy === o.id} onClick={() => setAccepting(o.id)}>
                Accept
              </Button>
              <Button size="sm" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={onOpenBoard}>
                View or cancel
              </Button>
            </div>
          )}
        </div>
      ))}

      {due.map((o) => (
        <div key={o.id} className="flex flex-col gap-2 rounded-[14px] bg-amber-500 px-4 py-3 text-charcoal sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <Clock className="mt-0.5 size-5 shrink-0 animate-pulse" aria-hidden />
            <div className="min-w-0">
              <p className="font-semibold">
                Is {o.payment_ref ?? "the order"} ready? {o.ready_at && <span className="font-normal">({minutesLate(o.ready_at, now)})</span>}
              </p>
              <p className="truncate text-sm">
                {o.customer.name ?? "Guest"} · {itemsLabel(o)} · {o.fulfilment === "pickup" ? "pickup" : "delivery"}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Button size="sm" disabled={busy === o.id}
              onClick={() => act(o, () => moveOrder(restaurantId, o.id, { step: "food_ready" }))}>
              {o.fulfilment === "pickup" ? "Ready for pickup" : "Food ready"}
            </Button>
            <Button size="sm" variant="outline" className="border-charcoal/30 bg-transparent" disabled={busy === o.id}
              onClick={() => act(o, () => snoozeOrderAlarm(restaurantId, o.id, 5))}>
              Snooze 5 min
            </Button>
          </div>
        </div>
      ))}

      {error && <p className="text-sm text-destructive">{error}</p>}

      {(ringing || !soundOn) && (
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <button type="button" onClick={toggleSound} className="inline-flex cursor-pointer items-center gap-1 underline-offset-4 hover:underline">
            {soundOn ? <Volume2 className="size-3.5" aria-hidden /> : <VolumeX className="size-3.5" aria-hidden />}
            {soundOn ? "Alarm sound on on this device" : "Alarm sound off on this device. Turn it on"}
          </button>
        </div>
      )}
    </div>
  );
}
