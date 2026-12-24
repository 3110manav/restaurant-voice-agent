"use client";

import { ShoppingBag, Truck } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchDeliveryToday, setDeliveryToday } from "@/lib/owner-api";
import { cn } from "@/lib/utils";

/**
 * "Delivery & pickup" or "Pickup only today": for a day with no one to deliver. While it is pickup only, the agent
 * says so in its greeting, takes pickup orders and turns down deliveries (app/phone/hours.py delivery_off). It goes
 * back to delivery by itself at 4 am, so nobody has to remember to switch it back.
 */
export function DeliveryToday({ restaurantId }: { restaurantId: string }) {
  const [off, setOff] = useState<boolean | null>(null); // null: loading, or this restaurant takes no phone orders
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchDeliveryToday(restaurantId)
      .then((r) => !cancelled && setOff(r.available ? r.delivery_off_today : null))
      .catch(() => !cancelled && setOff(null));
    return () => {
      cancelled = true;
    };
  }, [restaurantId]);

  async function choose(next: boolean) {
    if (busy || next === off) return;
    setBusy(true);
    setError(null);
    const before = off;
    setOff(next);
    try {
      const r = await setDeliveryToday(restaurantId, next);
      setOff(r.delivery_off_today);
    } catch (err) {
      setOff(before);
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (off === null) return null;

  const option = (value: boolean, label: string, Icon: typeof Truck) => (
    <button
      type="button"
      role="radio"
      aria-checked={off === value}
      disabled={busy}
      onClick={() => void choose(value)}
      className={cn(
        "flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 transition-colors disabled:cursor-wait",
        off === value
          ? value
            ? "bg-amber-500 text-white shadow-xs"
            : "bg-foreground text-background shadow-xs"
          : "text-muted-foreground hover:text-foreground"
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {label}
    </button>
  );

  return (
    <div className="flex flex-col items-end gap-1">
      <div
        role="radiogroup"
        aria-label="Delivery today"
        title="For a day with no one to deliver: calls are told it's pickup only, until tomorrow morning"
        className="flex items-center rounded-full border bg-background p-0.5 text-xs font-medium"
      >
        {option(false, "Delivery & pickup", Truck)}
        {option(true, "Pickup only today", ShoppingBag)}
      </div>
      {(error || off) && (
        <p className={cn("max-w-72 text-right text-[11px]", error ? "text-destructive" : "text-muted-foreground")}>
          {error ?? "Calls are told there's no delivery today. Delivery comes back on by itself at 4 am."}
        </p>
      )}
    </div>
  );
}
