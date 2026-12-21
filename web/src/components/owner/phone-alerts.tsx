"use client";

import { BellOff, BellRing } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchPushKey, subscribePush, unsubscribePush } from "@/lib/owner-api";
import { cn } from "@/lib/utils";

/**
 * "Alerts on this phone": signs this browser or Home-Screen app up for the restaurant's order alarms as
 * notifications (app/owner_push.py), so a new order or a food-ready timer reaches the owner with the app closed.
 * iPhones only allow it from the app added to the Home Screen.
 */

type State = "checking" | "unsupported" | "ios-home-screen" | "off-server" | "blocked" | "off" | "on" | "busy";

function urlBase64ToUint8Array(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function isIos(): boolean {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

function isStandalone(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
}

async function registration(): Promise<ServiceWorkerRegistration> {
  return (await navigator.serviceWorker.getRegistration("/")) ?? navigator.serviceWorker.register("/sw.js", { scope: "/" });
}

export function PhoneAlerts({ restaurantId }: { restaurantId: string }) {
  const [state, setState] = useState<State>("checking");
  const [key, setKey] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
      if (!supported) return setState(isIos() && !isStandalone() ? "ios-home-screen" : "unsupported");
      const { public_key } = await fetchPushKey().catch(() => ({ public_key: null }));
      if (cancelled) return;
      if (!public_key) return setState("off-server");
      setKey(public_key);
      if (Notification.permission === "denied") return setState("blocked");
      const sub = await (await registration()).pushManager.getSubscription();
      if (cancelled) return;
      if (sub) void subscribePush(restaurantId, sub.toJSON()).catch(() => undefined); // keep this restaurant signed up
      setState(sub ? "on" : "off");
    })().catch(() => !cancelled && setState("unsupported"));
    return () => {
      cancelled = true;
    };
  }, [restaurantId]);

  async function turnOn() {
    if (!key) return;
    setState("busy");
    setMessage(null);
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setState(permission === "denied" ? "blocked" : "off");
        return;
      }
      const reg = await registration();
      await navigator.serviceWorker.ready;
      const sub =
        (await reg.pushManager.getSubscription()) ??
        (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(key) }));
      await subscribePush(restaurantId, sub.toJSON());
      setState("on");
      setMessage("Alerts on. New orders and food-ready timers reach this phone even with the app closed.");
    } catch (err) {
      setState("off");
      setMessage((err as Error).message);
    }
  }

  async function turnOff() {
    setState("busy");
    try {
      const sub = await (await registration()).pushManager.getSubscription();
      if (sub) {
        await unsubscribePush(restaurantId, sub.endpoint).catch(() => undefined);
        await sub.unsubscribe();
      }
      setState("off");
      setMessage(null);
    } catch (err) {
      setState("on");
      setMessage((err as Error).message);
    }
  }

  if (state === "checking" || state === "unsupported" || state === "off-server") return null;

  const hint =
    state === "ios-home-screen"
      ? "On iPhone: tap Share, then Add to Home Screen, and open Sarthi from there to get order alerts."
      : state === "blocked"
        ? "Notifications are blocked for this site. Allow them in the browser's site settings to get order alerts."
        : message;

  return (
    <div className="flex flex-col items-end gap-1">
      {state !== "ios-home-screen" && state !== "blocked" && (
        <button
          type="button"
          onClick={state === "on" ? turnOff : turnOn}
          disabled={state === "busy"}
          title={state === "on" ? "Turn off order alerts on this phone" : "Get order alerts on this phone, even with the app closed"}
          className={cn(
            "flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium shadow-xs",
            state === "on" ? "border-emerald-300 bg-emerald-50 text-emerald-800" : "bg-background text-foreground"
          )}
        >
          {state === "on" ? <BellRing className="size-3.5" aria-hidden /> : <BellOff className="size-3.5" aria-hidden />}
          {state === "on" ? "Alerts on this device" : state === "busy" ? "Turning on…" : "Get alerts on this device"}
        </button>
      )}
      {hint && <p className="max-w-72 text-right text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}
