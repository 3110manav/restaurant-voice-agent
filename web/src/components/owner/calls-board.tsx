"use client";

import { useCallback, useState } from "react";

import { usePolling } from "@/components/owner/activity-tabs";
import { CallTranscript, callLength } from "@/components/owner/call-transcript";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { CartLine } from "@/lib/api";
import {
  fetchCallDetail,
  fetchCallsBoard,
  retryPosOrder,
  type BoardCustomer,
  type BoardOrder,
  type CallsBoard,
  type FunnelDay,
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
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Time</TableHead>
              <TableHead>Customer</TableHead>
              <TableHead>Order</TableHead>
              <TableHead>Special requests</TableHead>
              <TableHead>Delivery</TableHead>
              <TableHead className="text-right">Total</TableHead>
              <TableHead>Status</TableHead>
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
                  <TableCell className="max-w-56 text-sm">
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
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Last active</TableHead>
              <TableHead>Customer</TableHead>
              <TableHead>Left in the cart</TableHead>
              <TableHead>Delivery</TableHead>
              <TableHead className="text-right">Value</TableHead>
              <TableHead>Status</TableHead>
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
                  <TableCell className="max-w-56 text-sm">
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
