"use client";

import {
  ArrowDownRight,
  ArrowUpRight,
  CalendarDays,
  ChefHat,
  Clock3,
  IndianRupee,
  LifeBuoy,
  PhoneCall,
  Percent,
  ShoppingBag,
  Hourglass,
  ShoppingCart,
  Timer,
} from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import { callLength } from "@/components/owner/call-transcript";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchOverview, type Kpi, type OwnerOverview } from "@/lib/owner-api";
import { cn, formatPrice } from "@/lib/utils";

const PERIODS = [7, 30, 90] as const;

// One series per chart, so one hue (validated reference palette, slot 1) — stepped for dark mode, not flipped.
const VIZ_STYLE = `
.viz-root { --series-1: #2a78d6; --series-1-soft: rgba(42,120,214,0.14); --grid: rgba(120,113,108,0.18); }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root { --series-1: #3987e5; --series-1-soft: rgba(57,135,229,0.22); --grid: rgba(214,211,209,0.14); }
}
:root[data-theme="dark"] .viz-root, .dark .viz-root { --series-1: #3987e5; --series-1-soft: rgba(57,135,229,0.22); --grid: rgba(214,211,209,0.14); }
`;

function compact(n: number): string {
  if (n >= 10_000_000) return `${(n / 10_000_000).toFixed(1)}Cr`;
  if (n >= 100_000) return `${(n / 100_000).toFixed(1)}L`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(Math.round(n));
}

function rupees(n: number): string {
  return n >= 100_000 ? `₹${compact(n)}` : formatPrice(n);
}

function duration(minutes: number): string {
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return m ? `${h}h ${m}m` : `${h}h`;
}

function dayLabel(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function hourLabel(h: number): string {
  const suffix = h < 12 ? "am" : "pm";
  const hh = h % 12 === 0 ? 12 : h % 12;
  return `${hh}${suffix}`;
}

// ------------------------------------------------------------------- KPI tile --

function Change({ change, inverse, unit = "%" }: { change: number | null; inverse?: boolean; unit?: string }) {
  if (change === null || change === undefined) {
    return <span className="text-xs text-muted-foreground">no earlier data</span>;
  }
  if (change === 0) return <span className="text-xs text-muted-foreground">no change</span>;
  const up = change > 0;
  const good = inverse ? !up : up;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-xs font-medium",
        good
          ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
          : "bg-rose-500/10 text-rose-700 dark:text-rose-300"
      )}
    >
      <Icon className="size-3" aria-hidden />
      {Math.abs(change)}
      {unit}
      <span className="sr-only">{good ? " better" : " worse"} than the previous period</span>
    </span>
  );
}

function KpiTile({
  icon,
  label,
  value,
  kpi,
  hint,
  inverse,
  unit,
  accent,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  kpi?: Kpi;
  hint?: string;
  inverse?: boolean;
  unit?: string;
  accent?: boolean;
}) {
  return (
    <div
      className={cn(
        "group relative overflow-hidden rounded-2xl border bg-background p-4 shadow-xs transition-shadow hover:shadow-md",
        accent && "border-transparent bg-gradient-to-br from-stone-900 to-stone-700 text-white dark:from-stone-100 dark:to-stone-300 dark:text-stone-900"
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className={cn("text-xs font-medium", accent ? "text-white/70 dark:text-stone-700" : "text-muted-foreground")}>
          {label}
        </span>
        <span
          className={cn(
            "flex size-7 items-center justify-center rounded-lg",
            accent ? "bg-white/15 dark:bg-stone-900/10" : "bg-muted text-muted-foreground"
          )}
          aria-hidden
        >
          {icon}
        </span>
      </div>
      <p className="mt-3 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        {kpi && <Change change={kpi.change} inverse={inverse} unit={unit} />}
        {hint && <span className={cn("text-xs", accent ? "text-white/70 dark:text-stone-700" : "text-muted-foreground")}>{hint}</span>}
      </div>
    </div>
  );
}

// -------------------------------------------------------------- trend chart --

type Metric = "revenue" | "orders" | "calls";
const METRICS: { key: Metric; label: string }[] = [
  { key: "revenue", label: "Revenue" },
  { key: "orders", label: "Orders" },
  { key: "calls", label: "Calls" },
];

function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

function TrendChart({ series }: { series: OwnerOverview["series"] }) {
  const [metric, setMetric] = useState<Metric>("revenue");
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const W = 1000;
  const H = 260;
  const values = series.map((d) => d[metric]);
  const max = niceMax(Math.max(...values, 0));
  const x = (i: number) => (series.length <= 1 ? W / 2 : (i / (series.length - 1)) * W);
  const y = (v: number) => H - (v / max) * (H - 8) - 4;
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${line} L${W},${H} L0,${H} Z`;
  const total = values.reduce((a, b) => a + b, 0);
  const fmt = (v: number) => (metric === "revenue" ? rupees(v) : compact(v));
  const ticks = [0, 0.5, 1].map((f) => max * f);

  function onMove(e: React.PointerEvent) {
    const rect = box.current?.getBoundingClientRect();
    if (!rect || series.length === 0) return;
    const ratio = Math.min(Math.max((e.clientX - rect.left) / rect.width, 0), 1);
    setHover(Math.round(ratio * (series.length - 1)));
  }

  const h = hover !== null ? series[hover] : null;
  return (
    <section className="rounded-2xl border bg-background p-5 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{METRICS.find((m) => m.key === metric)?.label} per day</h3>
          <p className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{fmt(total)}</p>
        </div>
        <div className="flex rounded-lg border p-0.5" role="tablist" aria-label="Chart metric">
          {METRICS.map((m) => (
            <button
              key={m.key}
              type="button"
              role="tab"
              aria-selected={metric === m.key}
              onClick={() => setMetric(m.key)}
              className={cn(
                "rounded-md px-3 py-1 text-xs font-medium transition-colors",
                metric === m.key ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground"
              )}
            >
              {m.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3">
        <div className="flex h-[220px] flex-col justify-between py-0.5 text-right text-[11px] text-muted-foreground tabular-nums">
          {[...ticks].reverse().map((t) => (
            <span key={t}>{fmt(t)}</span>
          ))}
        </div>
        <div
          ref={box}
          className="relative h-[220px] touch-none"
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
          role="img"
          aria-label={`${metric} per day, ${series.length} days, total ${fmt(total)}`}
        >
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
            {ticks.map((t) => (
              <line key={t} x1={0} x2={W} y1={y(t)} y2={y(t)} stroke="var(--grid)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
            ))}
            <path d={area} fill="var(--series-1-soft)" />
            <path d={line} fill="none" stroke="var(--series-1)" strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            {hover !== null && (
              <line x1={x(hover)} x2={x(hover)} y1={0} y2={H} stroke="var(--series-1)" strokeOpacity={0.35} strokeWidth={1} vectorEffect="non-scaling-stroke" />
            )}
          </svg>
          {h && hover !== null && (
            <>
              <span
                className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-background"
                style={{ left: `${(x(hover) / W) * 100}%`, top: `${(y(values[hover]) / H) * 100}%`, background: "var(--series-1)" }}
              />
              <div
                className="pointer-events-none absolute top-0 z-10 min-w-36 -translate-x-1/2 rounded-lg border bg-popover px-3 py-2 text-xs shadow-lg"
                style={{ left: `${Math.min(Math.max((x(hover) / W) * 100, 12), 88)}%` }}
              >
                <p className="font-medium">{dayLabel(h.day)}</p>
                <p className="mt-1 flex justify-between gap-4"><span className="text-muted-foreground">Revenue</span><span className="tabular-nums">{rupees(h.revenue)}</span></p>
                <p className="flex justify-between gap-4"><span className="text-muted-foreground">Orders</span><span className="tabular-nums">{h.orders}</span></p>
                <p className="flex justify-between gap-4"><span className="text-muted-foreground">Calls</span><span className="tabular-nums">{h.calls}</span></p>
              </div>
            </>
          )}
        </div>
        <span />
        <div className="mt-2 flex justify-between text-[11px] text-muted-foreground">
          <span>{series[0] && dayLabel(series[0].day)}</span>
          <span>{series[Math.floor(series.length / 2)] && dayLabel(series[Math.floor(series.length / 2)].day)}</span>
          <span>{series.at(-1) && dayLabel(series.at(-1)!.day)}</span>
        </div>
      </div>
    </section>
  );
}

// ------------------------------------------------------------- busiest hours --

function HoursChart({ hours }: { hours: OwnerOverview["hours"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...hours.map((h) => h.orders), 1);
  const peak = hours.reduce((a, b) => (b.orders > a.orders ? b : a), hours[0]);
  return (
    <section className="rounded-2xl border bg-background p-5 shadow-xs">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">When guests order</h3>
        {peak && peak.orders > 0 && (
          <span className="text-xs text-muted-foreground">
            Busiest at <span className="font-medium text-foreground">{hourLabel(peak.hour)}</span>
          </span>
        )}
      </div>
      <div className="relative mt-4 flex h-36 items-end gap-[2px]" onPointerLeave={() => setHover(null)}>
        {hours.map((h) => (
          <div
            key={h.hour}
            className="relative flex h-full flex-1 items-end"
            onPointerEnter={() => setHover(h.hour)}
            aria-label={`${hourLabel(h.hour)}: ${h.orders} orders`}
          >
            <div
              className="w-full rounded-t-[4px] transition-opacity"
              style={{
                height: `${h.orders ? Math.max((h.orders / max) * 100, 4) : 0}%`,
                background: "var(--series-1)",
                opacity: hover === null || hover === h.hour ? 1 : 0.45,
              }}
            />
            {hover === h.hour && (
              <div className="pointer-events-none absolute -top-9 left-1/2 z-10 -translate-x-1/2 rounded-md border bg-popover px-2 py-1 text-xs whitespace-nowrap shadow-md">
                {hourLabel(h.hour)} · {h.orders} {h.orders === 1 ? "order" : "orders"}
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="mt-2 flex justify-between text-[11px] text-muted-foreground">
        <span>12am</span>
        <span>6am</span>
        <span>12pm</span>
        <span>6pm</span>
        <span>11pm</span>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- top dishes --

function TopDishes({ dishes }: { dishes: OwnerOverview["top_dishes"] }) {
  const max = Math.max(...dishes.map((d) => d.quantity), 1);
  return (
    <section className="rounded-2xl border bg-background p-5 shadow-xs">
      <h3 className="text-sm font-semibold">Most ordered</h3>
      {dishes.length === 0 ? (
        <p className="mt-6 text-sm text-muted-foreground">Dishes appear here once orders come in.</p>
      ) : (
        <ol className="mt-4 space-y-3">
          {dishes.map((d, i) => (
            <li key={d.name} className="space-y-1" title={`${d.quantity} sold · ${formatPrice(d.revenue)}`}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="truncate">
                  <span className="mr-2 text-xs text-muted-foreground tabular-nums">{i + 1}</span>
                  {d.name}
                </span>
                <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                  {d.quantity} · {rupees(d.revenue)}
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-muted">
                <div className="h-full rounded-full" style={{ width: `${(d.quantity / max) * 100}%`, background: "var(--series-1)" }} />
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

// ------------------------------------------------------------- kitchen (POS) --

function KitchenCard({ pos, fulfilment }: { pos: OwnerOverview["pos"]; fulfilment: Record<string, number> }) {
  const delivery = fulfilment.delivery ?? 0;
  const pickup = fulfilment.pickup ?? 0;
  const all = delivery + pickup;
  return (
    <section className="rounded-2xl border bg-background p-5 shadow-xs">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <ChefHat className="size-4 text-muted-foreground" aria-hidden /> Kitchen
      </h3>
      {pos.connected ? (
        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div className="rounded-xl bg-muted/60 p-3">
            <dt className="text-xs text-muted-foreground">Accepted in</dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">
              {pos.avg_accept_minutes === null ? "—" : `${pos.avg_accept_minutes} min`}
            </dd>
          </div>
          <div className="rounded-xl bg-muted/60 p-3">
            <dt className="text-xs text-muted-foreground">Delivered</dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">{pos.delivered}</dd>
          </div>
          <div className="rounded-xl bg-muted/60 p-3">
            <dt className="text-xs text-muted-foreground">Sent to POS</dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">{pos.sent}</dd>
          </div>
          <div className="rounded-xl bg-muted/60 p-3">
            <dt className="text-xs text-muted-foreground">Cancelled · failed</dt>
            <dd className="mt-1 text-lg font-semibold tabular-nums">
              {pos.cancelled} · {pos.failed}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="mt-3 text-sm text-muted-foreground">Connect your POS and orders go straight to the kitchen.</p>
      )}
      {all > 0 && (
        <div className="mt-5">
          <div className="flex justify-between text-xs text-muted-foreground">
            <span>Delivery {Math.round((delivery / all) * 100)}%</span>
            <span>Pickup {Math.round((pickup / all) * 100)}%</span>
          </div>
          <div className="mt-1.5 flex h-2 gap-[2px] overflow-hidden rounded-full">
            <div style={{ width: `${(delivery / all) * 100}%`, background: "var(--series-1)" }} className="rounded-l-full" />
            <div style={{ width: `${(pickup / all) * 100}%` }} className="rounded-r-full bg-muted-foreground/30" />
          </div>
        </div>
      )}
    </section>
  );
}

// --------------------------------------------------------------------- tab --

export function OverviewTab({ restaurantId, restaurantName }: { restaurantId: string; restaurantName: string }) {
  const [days, setDays] = useState<(typeof PERIODS)[number]>(30);
  const [data, setData] = useState<OwnerOverview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchOverview(restaurantId, days)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [restaurantId, days]);

  const greeting = useMemo(() => {
    const h = new Date().getHours();
    return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  }, []);

  const k = data?.kpis;
  return (
    <div className="viz-root flex flex-col gap-5">
      <style>{VIZ_STYLE}</style>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-muted-foreground">{greeting}</p>
          <h2 className="text-2xl font-semibold tracking-tight">Here&apos;s how {restaurantName} is doing</h2>
        </div>
        <div className="flex rounded-xl border bg-background p-1 shadow-xs" role="tablist" aria-label="Period">
          {PERIODS.map((p) => (
            <button
              key={p}
              type="button"
              role="tab"
              aria-selected={days === p}
              onClick={() => setDays(p)}
              className={cn(
                "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors",
                days === p ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground"
              )}
            >
              {p} days
            </button>
          ))}
        </div>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}
      {!k || !data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {Array.from({ length: 10 }).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-2xl" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <KpiTile accent icon={<IndianRupee className="size-4" />} label="Revenue through Sarthi" value={rupees(k.revenue.value ?? 0)} kpi={k.revenue} />
            <KpiTile icon={<ShoppingBag className="size-4" />} label="Orders taken" value={String(k.orders.value ?? 0)} kpi={k.orders} />
            <KpiTile
              icon={<CalendarDays className="size-4" />}
              label="Orders a day"
              value={String(k.orders_per_day.value ?? 0)}
              kpi={k.orders_per_day}
              hint={`average over ${days} days`}
            />
            <KpiTile icon={<Timer className="size-4" />} label="Staff time saved" value={duration(k.time_saved_minutes.value ?? 0)} kpi={k.time_saved_minutes} hint="on the phone" />
            <KpiTile icon={<Clock3 className="size-4" />} label="Average order" value={rupees(k.avg_order.value ?? 0)} kpi={k.avg_order} />
            <KpiTile icon={<PhoneCall className="size-4" />} label="Calls answered" value={String(k.calls.value ?? 0)} kpi={k.calls} />
            <KpiTile
              icon={<Hourglass className="size-4" />}
              label="Order call length"
              value={callLength(k.order_call_seconds.value)}
              kpi={k.order_call_seconds}
              inverse
              hint="average call that placed an order"
            />
            <KpiTile
              icon={<Percent className="size-4" />}
              label="Calls → orders"
              value={k.conversion.value === null ? "—" : `${k.conversion.value}%`}
              kpi={k.conversion}
              unit=" pts"
            />
            <KpiTile
              icon={<ShoppingCart className="size-4" />}
              label="Dropped carts"
              value={String(k.dropped_carts.value ?? 0)}
              kpi={k.dropped_carts}
              inverse
              hint={k.dropped_carts.amount ? `${rupees(k.dropped_carts.amount)} left behind` : undefined}
            />
            <KpiTile icon={<LifeBuoy className="size-4" />} label="Open support tickets" value={String(k.open_tickets.value ?? 0)} hint="waiting for you" />
          </div>

          <TrendChart series={data.series} />

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <HoursChart hours={data.hours} />
            </div>
            <KitchenCard pos={data.pos} fulfilment={data.fulfilment} />
          </div>
          <TopDishes dishes={data.top_dishes} />
          <p className="text-xs text-muted-foreground">
            {dayLabel(data.from)} – {dayLabel(data.to)}, India time. Changes compare with the {data.days} days before. Staff time
            saved is the time Sarthi spent on calls.
          </p>
        </>
      )}
    </div>
  );
}
