"use client";

import { Check, FileText, MapPin, Mic, Phone, Plus, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useUrlState } from "@/hooks/use-url-state";

import { usePolling } from "@/components/owner/activity-tabs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  approveRxOrder,
  fetchRxMedia,
  listRxOrders,
  markRxOrder,
  rejectRxOrder,
  type RxItem,
  type RxMedia,
  type RxOrder,
} from "@/lib/owner-api";
import { cn } from "@/lib/utils";

const FILTERS = [
  { key: "pending_review", label: "To review" },
  { key: "active", label: "Approved" },
  { key: "done", label: "Done" },
] as const;
type Filter = (typeof FILTERS)[number]["key"];

const STATUS_LABEL: Record<string, string> = {
  pending_review: "To review",
  confirmed: "Approved",
  out_for_delivery: "On the way",
  delivered: "Delivered",
  rejected: "Rejected",
};

function inFilter(order: RxOrder, filter: Filter): boolean {
  if (filter === "pending_review") return order.status === "pending_review";
  if (filter === "active") return order.status === "confirmed" || order.status === "out_for_delivery";
  return order.status === "delivered" || order.status === "rejected";
}

function since(iso: string): string {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 24 ? `${hours} h ago` : new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function PharmacyReviewTab({ restaurantId, readOnly }: { restaurantId: string; readOnly?: boolean }) {
  const load = useCallback(() => listRxOrders(restaurantId), [restaurantId]);
  const { data, error, refresh } = usePolling(load);
  const [filter, setFilter] = useUrlState<Filter>("rx_filter", "pending_review", FILTERS.map((f) => f.key));
  const [selected, setSelected] = useState<string | null>(null);

  const orders = useMemo(() => data?.orders ?? [], [data]);
  const shown = orders.filter((o) => inFilter(o, filter));
  const pendingCount = orders.filter((o) => o.status === "pending_review").length;
  const current = orders.find((o) => o.id === selected) ?? shown[0] ?? null;

  return (
    <div className="flex flex-col gap-4">
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => {
              setFilter(f.key);
              setSelected(null);
            }}
            className={cn(
              "cursor-pointer rounded-full border px-3.5 py-1.5 text-sm font-medium",
              filter === f.key ? "border-charcoal bg-charcoal text-white" : "bg-background text-muted-foreground hover:text-foreground"
            )}
          >
            {f.label}
            {f.key === "pending_review" && pendingCount > 0 && (
              <span className="ml-1.5 rounded-full bg-saffron px-1.5 text-xs text-charcoal">{pendingCount}</span>
            )}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <ul className="flex max-h-[75vh] flex-col gap-2 overflow-y-auto">
          {!data && <li className="text-sm text-muted-foreground">Loading…</li>}
          {data && shown.length === 0 && (
            <li className="rounded-[14px] border bg-background p-4 text-sm text-muted-foreground">
              {filter === "pending_review"
                ? "Nothing to review. New WhatsApp orders appear here the moment a customer confirms them."
                : "No orders here yet."}
            </li>
          )}
          {shown.map((o) => (
            <li key={o.id}>
              <button
                type="button"
                onClick={() => setSelected(o.id)}
                className={cn(
                  "w-full cursor-pointer rounded-[14px] border bg-background p-3 text-left transition-colors hover:border-charcoal/40",
                  current?.id === o.id && "border-charcoal ring-1 ring-charcoal"
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-semibold">{o.short_code}</span>
                  <span className="text-xs text-muted-foreground">{since(o.created_at)}</span>
                </div>
                <p className="mt-0.5 truncate text-sm font-medium">{o.customer_name || o.caller_phone}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {o.items.map((i) => i.name).join(", ")}
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {o.media.some((m) => m.kind !== "audio") && (
                    <Badge variant="outline" className="gap-1 text-[11px]">
                      <FileText className="size-3" /> Prescription
                    </Badge>
                  )}
                  {o.media.some((m) => m.kind === "audio") && (
                    <Badge variant="outline" className="gap-1 text-[11px]">
                      <Mic className="size-3" /> Voice note
                    </Badge>
                  )}
                  {o.status !== "pending_review" && (
                    <Badge variant="outline" className="text-[11px]">
                      {STATUS_LABEL[o.status] ?? o.status}
                      {o.eta && o.status === "confirmed" ? ` · ${o.eta}` : ""}
                    </Badge>
                  )}
                </div>
              </button>
            </li>
          ))}
        </ul>

        {current ? (
          <OrderReview
            key={current.id + current.status}
            restaurantId={restaurantId}
            order={current}
            etaChoices={data?.eta_choices ?? []}
            readOnly={readOnly}
            onDone={refresh}
          />
        ) : (
          <div className="hidden rounded-[14px] border border-dashed lg:block" />
        )}
      </div>
    </div>
  );
}

function MediaView({ restaurantId, orderId, media }: { restaurantId: string; orderId: string; media: RxMedia }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const visual = media.kind !== "audio";

  useEffect(() => {
    if (!visual) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    fetchRxMedia(restaurantId, orderId, media.index)
      .then((u) => {
        objectUrl = u;
        if (!cancelled) setUrl(u);
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [restaurantId, orderId, media.index, visual]);

  if (!visual) {
    return (
      <div className="rounded-xl border bg-muted/40 p-3 text-sm">
        <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
          <Mic className="size-3.5" /> Voice note (transcribed)
        </p>
        <p className="italic">&ldquo;{media.transcript}&rdquo;</p>
      </div>
    );
  }
  const isPdf = media.mime === "application/pdf";
  return (
    <div className="rounded-xl border bg-muted/40 p-3">
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
        <FileText className="size-3.5" /> {isPdf ? "Prescription (PDF)" : "Prescription photo"}
        {media.caption ? ` · “${media.caption}”` : ""}
      </p>
      {error && <p className="text-xs text-destructive">{error}</p>}
      {!url && !error && <div className="h-40 animate-pulse rounded-lg bg-muted" />}
      {url &&
        (isPdf ? (
          <a href={url} target="_blank" rel="noreferrer" className="text-sm underline underline-offset-4">
            Open the PDF
          </a>
        ) : (
          <a href={url} target="_blank" rel="noreferrer" title="Open full size">
            {/* eslint-disable-next-line @next/next/no-img-element -- a private blob URL, not an optimisable asset */}
            <img src={url} alt="Prescription sent by the customer" className="max-h-[420px] w-full rounded-lg object-contain" />
          </a>
        ))}
      {media.read && (
        <div className="mt-2 text-xs text-muted-foreground">
          <p className="font-medium text-foreground">
            Read by Sarthi{media.read.legible ? "" : " (hard to read, please check the photo)"}:
          </p>
          {media.read.medicines.length === 0 ? (
            <p>No medicine names could be read.</p>
          ) : (
            <ul className="mt-0.5 list-inside list-disc">
              {media.read.medicines.map((m, i) => (
                <li key={i} className={cn(m.confidence === "low" && "text-amber-700")}>
                  {[m.name, m.strength, m.form].filter(Boolean).join(" ")}
                  {m.confidence !== "high" ? ` (${m.confidence} confidence)` : ""}
                </li>
              ))}
            </ul>
          )}
          {(media.read.patient_name || media.read.doctor_name) && (
            <p className="mt-1">
              {media.read.patient_name && `Patient: ${media.read.patient_name}. `}
              {media.read.doctor_name && `Doctor: ${media.read.doctor_name}.`}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function OrderReview({
  restaurantId,
  order,
  etaChoices,
  readOnly,
  onDone,
}: {
  restaurantId: string;
  order: RxOrder;
  etaChoices: string[];
  readOnly?: boolean;
  onDone: () => Promise<void> | void;
}) {
  const pending = order.status === "pending_review";
  const [items, setItems] = useState<RxItem[]>(order.items.map((i) => ({ ...i })));
  const [eta, setEta] = useState(order.eta ?? "");
  const [total, setTotal] = useState(order.total ? String(order.total) : "");
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const editable = pending && !readOnly;
  const update = (index: number, patch: Partial<RxItem>) =>
    setItems((list) => list.map((item, i) => (i === index ? { ...item, ...patch, quantity_given: true } : item)));

  async function run(action: () => Promise<{ customer_told: boolean }>, success: string) {
    setBusy(true);
    setMessage(null);
    try {
      const result = await action();
      setMessage({ ok: true, text: result.customer_told ? `${success} The customer has been told on WhatsApp.` : `${success} WhatsApp isn't set up, so the customer wasn't messaged.` });
      await onDone();
    } catch (err) {
      setMessage({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const approve = () =>
    run(
      () =>
        approveRxOrder(restaurantId, order.id, {
          eta,
          total: total.trim() ? Number(total) : null,
          note: note.trim() || null,
          items: items.filter((i) => i.name.trim()),
        }),
      "Approved."
    );

  return (
    <div className="flex flex-col gap-4 rounded-[14px] border bg-background p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-mono text-xl font-bold">{order.short_code}</p>
          <p className="text-xs text-muted-foreground">
            {new Date(order.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · WhatsApp ·
            Cash on delivery
          </p>
        </div>
        <Badge variant="outline">{STATUS_LABEL[order.status] ?? order.status}</Badge>
      </div>

      <div className="grid gap-2 rounded-xl bg-muted/40 p-3 text-sm sm:grid-cols-2">
        <div>
          <p className="font-medium">{order.customer_name || "Customer"}</p>
          {order.caller_phone && (
            <a href={`tel:${order.caller_phone}`} className="flex items-center gap-1.5 text-muted-foreground hover:text-foreground">
              <Phone className="size-3.5" /> {order.caller_phone}
            </a>
          )}
        </div>
        <p className="flex items-start gap-1.5 text-muted-foreground">
          <MapPin className="mt-0.5 size-3.5 shrink-0" /> {order.address || "No address"}
        </p>
      </div>

      {order.media.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {order.media.map((m) => (
            <MediaView key={m.index} restaurantId={restaurantId} orderId={order.id} media={m} />
          ))}
        </div>
      )}

      <div>
        <p className="mb-2 text-sm font-semibold">Medicines {editable && <span className="font-normal text-muted-foreground">· edit before approving if needed</span>}</p>
        <div className="flex flex-col gap-2">
          {items.map((item, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2 rounded-lg border p-2">
              {editable ? (
                <>
                  <Input
                    aria-label="Quantity"
                    type="number"
                    min={1}
                    max={99}
                    value={item.quantity}
                    onChange={(e) => update(i, { quantity: Number(e.target.value) || 1 })}
                    className={cn("w-16", item.quantity_given === false && "border-amber-500")}
                  />
                  <Input aria-label="Medicine" value={item.name} onChange={(e) => update(i, { name: e.target.value })} className="min-w-40 flex-1" />
                  <Input aria-label="Strength" placeholder="Strength" value={item.strength ?? ""} onChange={(e) => update(i, { strength: e.target.value })} className="w-28" />
                  <Button type="button" size="icon" variant="ghost" aria-label="Remove" onClick={() => setItems((l) => l.filter((_, j) => j !== i))}>
                    <Trash2 className="size-4" />
                  </Button>
                </>
              ) : (
                <span className="text-sm">
                  {item.quantity} × {[item.name, item.strength].filter(Boolean).join(" ")}
                </span>
              )}
              {(item.note || item.quantity_given === false) && (
                <p className="w-full text-xs text-amber-700">
                  {[item.quantity_given === false ? "Customer didn't say how many" : "", item.note].filter(Boolean).join(" · ")}
                </p>
              )}
            </div>
          ))}
          {editable && (
            <Button type="button" variant="outline" size="sm" className="self-start" onClick={() => setItems((l) => [...l, { name: "", quantity: 1, quantity_given: true }])}>
              <Plus className="size-4" /> Add medicine
            </Button>
          )}
        </div>
      </div>

      {editable && !rejecting && (
        <div className="flex flex-col gap-3 border-t pt-4">
          <div>
            <p className="mb-1.5 text-sm font-semibold">Delivery time</p>
            <div className="flex flex-wrap gap-2">
              {etaChoices.map((choice) => (
                <button
                  key={choice}
                  type="button"
                  onClick={() => setEta(choice)}
                  className={cn(
                    "cursor-pointer rounded-full border px-3 py-1.5 text-sm",
                    eta === choice ? "border-charcoal bg-charcoal text-white" : "hover:border-charcoal/40"
                  )}
                >
                  {choice}
                </button>
              ))}
              <Input
                aria-label="Other delivery time"
                placeholder="Other, e.g. 6 pm"
                value={etaChoices.includes(eta) ? "" : eta}
                onChange={(e) => setEta(e.target.value)}
                className="h-9 w-40"
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-semibold">
              Bill amount (₹) <span className="font-normal text-muted-foreground">optional</span>
              <Input type="number" min={0} inputMode="decimal" value={total} onChange={(e) => setTotal(e.target.value)} className="mt-1 h-9" />
            </label>
            <label className="text-sm font-semibold">
              Note for the customer <span className="font-normal text-muted-foreground">optional</span>
              <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Azithral swapped for Azee 500" className="mt-1 h-9" />
            </label>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={busy || !eta.trim() || items.every((i) => !i.name.trim())} onClick={approve} className="bg-emerald-600 text-white hover:bg-emerald-700">
              <Check className="size-4" /> Approve and tell the customer
            </Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => setRejecting(true)}>
              <X className="size-4" /> Reject
            </Button>
          </div>
        </div>
      )}

      {editable && rejecting && (
        <div className="flex flex-col gap-2 border-t pt-4">
          <label className="text-sm font-semibold">
            Reason (the customer sees this)
            <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. This needs a valid prescription" className="mt-1 h-9" />
          </label>
          <div className="flex gap-2">
            <Button type="button" variant="destructive" disabled={busy || !reason.trim()} onClick={() => run(() => rejectRxOrder(restaurantId, order.id, reason), "Rejected.")}>
              Reject order
            </Button>
            <Button type="button" variant="ghost" onClick={() => setRejecting(false)}>
              Back
            </Button>
          </div>
        </div>
      )}

      {!pending && (
        <div className="flex flex-col gap-2 border-t pt-4 text-sm">
          {order.status !== "rejected" && (
            <p>
              Delivery: <span className="font-semibold">{order.eta}</span>
              {order.total ? <> · Bill: <span className="font-semibold">₹{order.total}</span></> : null}
            </p>
          )}
          {order.review_note && <p className="text-muted-foreground">Note: {order.review_note}</p>}
          {!readOnly && (order.status === "confirmed" || order.status === "out_for_delivery") && (
            <div className="flex gap-2">
              {order.status === "confirmed" && (
                <Button type="button" variant="outline" disabled={busy} onClick={() => run(() => markRxOrder(restaurantId, order.id, "out_for_delivery"), "Marked on the way.")}>
                  Out for delivery
                </Button>
              )}
              <Button type="button" variant="outline" disabled={busy} onClick={() => run(() => markRxOrder(restaurantId, order.id, "delivered"), "Marked delivered.")}>
                Delivered
              </Button>
            </div>
          )}
        </div>
      )}

      {message && <p className={cn("text-sm", message.ok ? "text-emerald-700" : "text-destructive")}>{message.text}</p>}
    </div>
  );
}
