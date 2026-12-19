"use client";

import { useCallback, useState } from "react";

import { usePolling } from "@/components/owner/activity-tabs";
import { CallTranscript, callLength } from "@/components/owner/call-transcript";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { CartLine } from "@/lib/api";
import {
  fetchCallDetail,
  fetchCallsBoard,
  moveOrder,
  retryPosOrder,
  type BoardCustomer,
  type BoardOrder,
  type CallsBoard,
  type FunnelDay,
  type KitchenStep,
  type TranscriptLine,
} from "@/lib/owner-api";
import { formatPrice, formatRequestType, formatTime } from "@/lib/utils";

/** The table-QR pilot is parked: its orders only show when this is switched on for the build. */
const SHOW_TABLE_ORDERS = process.env.NEXT_PUBLIC_TABLE_PILOT === "1";

function todayInIndia(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

function Customer({ customer }: { customer: BoardCustomer }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="font-medium">{customer.name ?? "Name not given"}</span>
      <span className="text-xs text-muted-foreground">{customer.phone ?? "No number"}</span>
      <span className="flex flex-wrap gap-1">
        {customer.orders > 1 && <Badge variant="secondary">Returning · {customer.orders} orders</Badge>}
        {customer.phone && (
          <Badge variant="outline" className="text-[10px]">
            {customer.verified ? "Caller ID" : "Number given"}
          </Badge>
        )}
      </span>
    </div>
  );
}

/** One dish per line, and what the guest asked for on it right underneath, where the kitchen reads. */
function Dishes({ items }: { items: CartLine[] }) {
  return (
    <ul className="flex flex-col gap-1">
      {items.map((line, i) => (
        <li key={`${line.id}-${i}`}>
          {line.quantity}× {line.name}
          {line.variant ? ` (${line.variant})` : ""}
          {line.note && <span className="block text-xs font-medium text-amber-700 dark:text-amber-400">↳ {line.note}</span>}
        </li>
      ))}
    </ul>
  );
}

function Requests({ order }: { order: BoardOrder }) {
  const lines = [order.special_requests, ...order.requests.map((r) => `${formatRequestType(r.type)}: ${r.details}`)].filter(
    (text): text is string => Boolean(text)
  );
  if (lines.length === 0) return <span className="text-muted-foreground">—</span>;
  return (
    <ul className="flex flex-col gap-1 text-sm">
      {lines.map((text, i) => (
        <li key={i} className="font-medium text-amber-700 dark:text-amber-400">
          {text}
        </li>
      ))}
    </ul>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-lg border bg-background px-4 py-3">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </div>
  );
}

function sum(days: FunnelDay[], key: "calls" | "ordered" | "dropped_carts" | "dropped_value"): number {
  return days.reduce((total, d) => total + Number(d[key] ?? 0), 0);
}

function Summary({ funnel }: { funnel: FunnelDay[] }) {
  const today = funnel.filter((d) => d.day === todayInIndia());
  const calls = sum(funnel, "calls");
  const conversion = calls ? Math.round((sum(funnel, "ordered") / calls) * 100) : 0;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      <Stat label="Calls today" value={String(sum(today, "calls"))} hint={`${sum(funnel, "calls")} in the last 30 days`} />
      <Stat label="Orders today" value={String(sum(today, "ordered"))} hint={`${sum(funnel, "ordered")} in the last 30 days`} />
      <Stat label="Calls that became orders" value={`${conversion}%`} hint="last 30 days" />
      <Stat
        label="Left without ordering"
        value={String(sum(funnel, "dropped_carts"))}
        hint={`${formatPrice(sum(funnel, "dropped_value"))} in their carts, last 30 days`}
      />
    </div>
  );
}

const POS_STATUS: Record<string, string> = {
  placed: "Waiting for the kitchen",
  accepted: "Accepted",
  food_ready: "Food ready",
  dispatched: "Out for delivery",
  delivered: "Delivered",
  cancelled: "Cancelled",
};

/** Where the order stands in the restaurant's POS (Petpooja), with a Retry when sending it failed. */
function PosStatus({ order, restaurantId }: { order: BoardOrder; restaurantId?: string }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const state = order.pos_relay_state;
  if (!state || state === "skipped") return null;

  let label: string;
  let tone = "text-muted-foreground";
  if (state === "sent") {
    label = POS_STATUS[order.pos_status ?? "placed"] ?? (order.pos_status ?? "Sent").replace(/_/g, " ");
    if (order.pos_status === "cancelled") tone = "text-destructive";
    else if (order.pos_status && order.pos_status !== "placed") tone = "text-emerald-600 dark:text-emerald-400";
  } else if (state === "failed") {
    label = "Not sent";
    tone = "text-destructive";
  } else {
    label = "Sending…";
  }
  const prep = order.pos_meta?.minimum_prep_time;
  const cancelReason = order.pos_meta?.cancel_reason;

  return (
    <div className="mt-1 rounded-md border px-2 py-1 text-xs">
      <span className="font-medium">Petpooja:</span> <span className={tone}>{label}</span>
      {state === "sent" && order.pos_order_id && (
        <span className="text-muted-foreground"> · #{order.pos_order_id}</span>
      )}
      {prep ? <span className="block text-muted-foreground">Ready in ~{prep} min</span> : null}
      {cancelReason && <span className="block text-muted-foreground">{cancelReason}</span>}
      {state === "failed" && order.pos_error && (
        <span className="block max-w-56 text-muted-foreground">{order.pos_error}</span>
      )}
      {state === "failed" && restaurantId && (
        <Button
          size="sm"
          variant="outline"
          className="mt-1 h-6 text-xs"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setNote(null);
            try {
              await retryPosOrder(restaurantId, order.id);
              setNote("Sent. It updates in a few seconds.");
            } catch (err) {
              setNote((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Sending…" : "Retry"}
        </Button>
      )}
      {note && <span className="block text-muted-foreground">{note}</span>}
    </div>
  );
}

const PREP_MINUTES = [15, 20, 30, 45, 60];

/**
 * The kitchen's steps for a restaurant without a POS: accept with a time, food ready, out for delivery, delivered,
 * or cancel. Each step sends the guest the same WhatsApp a POS restaurant's guest gets (app/phone/kitchen.py).
 */
function KitchenSteps({ order, restaurantId }: { order: BoardOrder; restaurantId?: string }) {
  const [current, setCurrent] = useState<BoardOrder>(order);
  const [form, setForm] = useState<"accept" | "dispatch" | "cancel" | null>(null);
  const [rider, setRider] = useState({ name: "", phone: "" });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  // The board polls: a newer step from the server wins over what this row last saw.
  const shown = (order.pos_meta?.history?.length ?? 0) >= (current.pos_meta?.history?.length ?? 0) ? order : current;
  const steps = shown.next_steps ?? [];
  const managed = !shown.pos_relay_state || shown.pos_relay_state === "skipped";
  if (!managed || (!shown.pos_status && steps.length === 0)) return null;

  const pickup = shown.fulfilment === "pickup";
  const label = (step: string | null | undefined) =>
    step === "food_ready" && pickup ? "Ready for pickup" : step === "delivered" && pickup ? "Picked up" : POS_STATUS[step ?? "placed"];

  async function take(step: KitchenStep, extra: Record<string, unknown> = {}) {
    if (!restaurantId) return;
    setBusy(true);
    setNote(null);
    try {
      const { order: moved } = await moveOrder(restaurantId, shown.id, { step, ...extra });
      setCurrent({ ...shown, ...moved });
      setForm(null);
    } catch (err) {
      setNote((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const prep = shown.pos_meta?.minimum_prep_time;
  const tone =
    shown.pos_status === "cancelled"
      ? "text-destructive"
      : shown.pos_status
        ? "text-emerald-600 dark:text-emerald-400"
        : "text-muted-foreground";
  return (
    <div className="mt-1 flex flex-col gap-1 rounded-md border px-2 py-1 text-xs">
      <span>
        <span className="font-medium">Kitchen:</span> <span className={tone}>{label(shown.pos_status)}</span>
      </span>
      {prep && shown.pos_status === "accepted" ? <span className="text-muted-foreground">Ready in ~{prep} min</span> : null}
      {shown.pos_meta?.rider_name && <span className="text-muted-foreground">Rider: {shown.pos_meta.rider_name}</span>}
      {shown.pos_meta?.cancel_reason && shown.pos_status === "cancelled" && (
        <span className="text-muted-foreground">{shown.pos_meta.cancel_reason}</span>
      )}
      {restaurantId && steps.length > 0 && form === null && (
        <div className="flex flex-wrap gap-1">
          {steps.includes("accepted") && (
            <Button size="sm" className="h-6 text-xs" disabled={busy} onClick={() => setForm("accept")}>
              Accept
            </Button>
          )}
          {steps.includes("food_ready") && (
            <Button size="sm" variant="outline" className="h-6 text-xs" disabled={busy} onClick={() => take("food_ready")}>
              {label("food_ready")}
            </Button>
          )}
          {steps.includes("dispatched") && (
            <Button size="sm" variant="outline" className="h-6 text-xs" disabled={busy} onClick={() => setForm("dispatch")}>
              Out for delivery
            </Button>
          )}
          {steps.includes("delivered") && (
            <Button size="sm" variant="outline" className="h-6 text-xs" disabled={busy} onClick={() => take("delivered")}>
              {label("delivered")}
            </Button>
          )}
          {steps.includes("cancelled") && (
            <Button size="sm" variant="ghost" className="h-6 text-xs text-destructive" disabled={busy} onClick={() => setForm("cancel")}>
              Cancel
            </Button>
          )}
        </div>
      )}
      {form === "accept" && (
        <div className="flex flex-col gap-1">
          <span className="text-muted-foreground">Ready in how long? The guest is told on WhatsApp.</span>
          <div className="flex flex-wrap gap-1">
            {PREP_MINUTES.map((m) => (
              <Button key={m} size="sm" variant="outline" className="h-6 text-xs" disabled={busy}
                onClick={() => take("accepted", { prep_minutes: m })}>
                {m} min
              </Button>
            ))}
            <Button size="sm" variant="ghost" className="h-6 text-xs" onClick={() => setForm(null)}>Back</Button>
          </div>
        </div>
      )}
      {form === "dispatch" && (
        <div className="flex flex-col gap-1">
          <Input className="h-7 text-xs" placeholder="Rider name (optional)" value={rider.name}
            onChange={(e) => setRider({ ...rider, name: e.target.value })} />
          <Input className="h-7 text-xs" placeholder="Rider phone (optional)" value={rider.phone}
            onChange={(e) => setRider({ ...rider, phone: e.target.value })} />
          <div className="flex gap-1">
            <Button size="sm" className="h-6 text-xs" disabled={busy}
              onClick={() => take("dispatched", { rider_name: rider.name, rider_phone: rider.phone })}>
              Send out
            </Button>
            <Button size="sm" variant="ghost" className="h-6 text-xs" onClick={() => setForm(null)}>Back</Button>
          </div>
        </div>
      )}
      {form === "cancel" && (
        <div className="flex flex-col gap-1">
          <Input className="h-7 text-xs" placeholder="Why? The guest reads this" value={reason}
            onChange={(e) => setReason(e.target.value)} />
          <div className="flex gap-1">
            <Button size="sm" variant="destructive" className="h-6 text-xs" disabled={busy || !reason.trim()}
              onClick={() => take("cancelled", { reason })}>
              Cancel order
            </Button>
            <Button size="sm" variant="ghost" className="h-6 text-xs" onClick={() => setForm(null)}>Back</Button>
          </div>
        </div>
      )}
      {note && <span className="text-destructive">{note}</span>}
    </div>
  );
}

const CALL_OUTCOME: Record<string, string> = {
  ordered: "Ordered",
  callback: "Asked for a call back",
  abandoned: "Hung up",
  in_progress: "On the call",
};

export function CallsBoardTab({ restaurantId }: { restaurantId: string }) {
  const load = useCallback(() => fetchCallsBoard(restaurantId), [restaurantId]);
  const { data, error } = usePolling<CallsBoard>(load);
  return <CallsBoardView data={data} error={error} restaurantId={restaurantId} />;
}

export function CallsBoardView({
  data,
  error,
  restaurantId,
}: {
  data: CallsBoard | null;
  error: string | null;
  /** Needed to load a call's transcript; without it (a preview) the button is hidden. */
  restaurantId?: string;
}) {
  const orders = (data?.orders ?? []).filter((o) => SHOW_TABLE_ORDERS || o.channel !== "table");
  const [reading, setReading] = useState<BoardOrder | null>(null);
  const [transcript, setTranscript] = useState<
    { callId: string; lines: TranscriptLine[]; seconds: number | null } | { callId: string; error: string } | null
  >(null);

  async function readCall(order: BoardOrder) {
    if (!order.call || !restaurantId) return;
    setReading(order);
    setTranscript(null);
    const callId = order.call.id;
    try {
      const call = await fetchCallDetail(restaurantId, callId);
      setTranscript({ callId, lines: call.transcript, seconds: call.seconds });
    } catch (err) {
      setTranscript({ callId, error: (err as Error).message });
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {error && <p className="text-sm text-destructive">{error}</p>}
      {data && <Summary funnel={data.funnel} />}
      <div className="rounded-lg border bg-background">
        <Table className="min-w-[1080px] table-fixed [&_td]:whitespace-normal [&_td]:break-words">
          <TableHeader>
            <TableRow>
              <TableHead className="w-24">Time</TableHead>
              <TableHead className="w-40">Customer</TableHead>
              <TableHead>Order</TableHead>
              <TableHead className="w-40">Special requests</TableHead>
              <TableHead className="w-52">Delivery</TableHead>
              <TableHead className="w-24 text-right">Total</TableHead>
              <TableHead className="w-60">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {orders.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7} className="text-center text-muted-foreground">
                  {data ? "No orders yet. They appear here the moment a caller confirms one." : "Loading…"}
                </TableCell>
              </TableRow>
            ) : (
              orders.map((o) => (
                <TableRow key={o.id} className="align-top">
                  <TableCell className="text-xs whitespace-nowrap text-muted-foreground">
                    {formatTime(o.created_at)}
                    {o.payment_ref && <span className="block font-mono">{o.payment_ref}</span>}
                  </TableCell>
                  <TableCell>
                    <Customer customer={o.customer} />
                  </TableCell>
                  <TableCell>
                    <Dishes items={o.items} />
                  </TableCell>
                  <TableCell>
                    <Requests order={o} />
                  </TableCell>
                  <TableCell className="text-sm">
                    <Badge variant="outline" className="capitalize">
                      {o.fulfilment === "dine_in" ? "Dine in" : (o.fulfilment ?? "—")}
                    </Badge>
                    {o.fulfilment === "delivery" && o.address && (
                      <span className="mt-1 block text-xs text-muted-foreground">{o.address}</span>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-medium whitespace-nowrap">{formatPrice(o.total)}</TableCell>
                  <TableCell>
                    <div className="flex flex-col items-start gap-1">
                      <Badge variant="outline" className="capitalize">
                        {o.status.replace(/_/g, " ")}
                      </Badge>
                      {o.payment_status && (
                        <span className="text-xs text-muted-foreground capitalize">{o.payment_status}</span>
                      )}
                      <PosStatus order={o} restaurantId={restaurantId} />
                      <KitchenSteps key={`${o.id}:${o.pos_status ?? ""}`} order={o} restaurantId={restaurantId} />
                      {o.call?.outcome && (
                        <span className="text-xs text-muted-foreground">Call: {CALL_OUTCOME[o.call.outcome] ?? o.call.outcome}</span>
                      )}
                      {o.call && restaurantId && (
                        <Button size="sm" variant="outline" className="mt-1 h-7" onClick={() => readCall(o)}>
                          Transcript
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
      <Sheet open={reading !== null} onOpenChange={(open) => !open && setReading(null)}>
        <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-lg">
          {reading && (
            <>
              <SheetHeader>
                <SheetTitle>Call transcript{reading.payment_ref ? ` · ${reading.payment_ref}` : ""}</SheetTitle>
                <SheetDescription>
                  {reading.customer.name ?? "Caller"} · {reading.customer.phone ?? "no number"} · {formatTime(reading.created_at)} ·{" "}
                  {formatPrice(reading.total)}
                </SheetDescription>
              </SheetHeader>
              <div className="px-4 pb-6">
                {!transcript || transcript.callId !== reading.call?.id ? (
                  <Skeleton className="h-48" />
                ) : "error" in transcript ? (
                  <p className="text-sm text-destructive">{transcript.error}</p>
                ) : (
                  <>
                    <p className="mb-3 text-sm">
                      <span className="text-muted-foreground">Call length:</span>{" "}
                      <span className="font-medium">{callLength(transcript.seconds)}</span>
                    </p>
                    <CallTranscript lines={transcript.lines} />
                  </>
                )}
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}

export function DroppedCartsTab({ restaurantId }: { restaurantId: string }) {
  const load = useCallback(() => fetchCallsBoard(restaurantId), [restaurantId]);
  const { data, error } = usePolling<CallsBoard>(load);
  return <DroppedCartsView data={data} error={error} />;
}

export function DroppedCartsView({ data, error }: { data: CallsBoard | null; error: string | null }) {
  const carts = data?.dropped_carts ?? [];
  const waiting = carts.filter((c) => c.status === "abandoned");

  return (
    <div className="flex flex-col gap-3">
      {error && <p className="text-sm text-destructive">{error}</p>}
      <p className="text-sm text-muted-foreground">
        Callers who put dishes in their cart and hung up.
        {data && ` ${waiting.length} still within the window to win back, worth ${formatPrice(waiting.reduce((t, c) => t + c.total, 0))}.`}
      </p>
      <div className="rounded-lg border bg-background">
        <Table className="min-w-[900px] table-fixed [&_td]:whitespace-normal [&_td]:break-words">
          <TableHeader>
            <TableRow>
              <TableHead className="w-28">Last active</TableHead>
              <TableHead className="w-40">Customer</TableHead>
              <TableHead>Left in the cart</TableHead>
              <TableHead className="w-52">Delivery</TableHead>
              <TableHead className="w-24 text-right">Value</TableHead>
              <TableHead className="w-48">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {carts.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="text-center text-muted-foreground">
                  {data ? "No dropped carts." : "Loading…"}
                </TableCell>
              </TableRow>
            ) : (
              carts.map((c) => (
                <TableRow key={c.id} className="align-top">
                  <TableCell className="text-xs whitespace-nowrap text-muted-foreground">{formatTime(c.last_activity_at)}</TableCell>
                  <TableCell>
                    <Customer customer={c.customer} />
                  </TableCell>
                  <TableCell>
                    <Dishes items={c.items} />
                    {c.special_requests && (
                      <span className="mt-1 block text-xs font-medium text-amber-700 dark:text-amber-400">{c.special_requests}</span>
                    )}
                  </TableCell>
                  <TableCell className="text-sm">
                    {c.fulfilment ? (
                      <Badge variant="outline" className="capitalize">
                        {c.fulfilment}
                      </Badge>
                    ) : (
                      <span className="text-muted-foreground">Not chosen yet</span>
                    )}
                    {c.address && <span className="mt-1 block text-xs text-muted-foreground">{c.address}</span>}
                  </TableCell>
                  <TableCell className="text-right font-medium whitespace-nowrap">{formatPrice(c.total)}</TableCell>
                  <TableCell>
                    <Badge variant={c.status === "abandoned" ? "secondary" : "outline"}>
                      {c.status === "abandoned" ? "Can be won back" : "Expired"}
                    </Badge>
                    {c.recovery_attempts > 0 && (
                      <span className="mt-1 block text-xs text-muted-foreground">{c.recovery_attempts} follow-up(s)</span>
                    )}
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
