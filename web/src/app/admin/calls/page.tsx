"use client";

import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

// Calls are priced from this day on (app/phone/call_cost.py REPORT_FROM); earlier calls aren't shown.
const FIRST_DAY = "2026-12-09";
const REFRESH_MS = 15000;
const IST = "Asia/Kolkata";

// One call's cost to Sarthi, from GET /admin/call-costs. GST is not included anywhere on this page.
type CallCost = {
  id: string;
  started_at: string;
  restaurant: string;
  order_ref: string | null;
  order_total: number | null;
  seconds: number | null;
  channel: string | null;
  billed_minutes: number | null;
  agent_rate: number | null;
  agent_cost: number | null;
  telephony_pulses: number | null;
  pulse_seconds: number | null;
  pulse_rate: number | null;
  telephony_cost: number | null;
  total_cost: number | null;
};

const rupees = (n: number | null | undefined) => (n == null ? "—" : `₹${n.toFixed(2)}`);

// 1h 05m, 4m 12s, 25s: how long the agent was on the phone.
const duration = (seconds: number) => {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.round(seconds % 60);
  if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m) return `${m}m ${String(s).padStart(2, "0")}s`;
  return `${s}s`;
};

type RestaurantSummary = {
  name: string;
  calls: number;
  orders: number;
  orderValue: number; // sum of order totals, for the average order
  orderCallSeconds: number; // talk time of calls that placed an order
  minutes: number;
  seconds: number;
  cost: number;
};

const EMPTY = { calls: 0, orders: 0, orderValue: 0, orderCallSeconds: 0, minutes: 0, seconds: 0, cost: 0 };

// One row per restaurant: calls, orders placed, agent minutes billed, the time the agent spent on the phone in the
// restaurant's place (time saved), and what it cost Sarthi.
function summarise(calls: CallCost[]): RestaurantSummary[] {
  const byName = new Map<string, RestaurantSummary>();
  for (const c of calls) {
    const name = c.restaurant || "Unknown";
    const row = byName.get(name) ?? { name, ...EMPTY };
    row.calls += 1;
    if (c.order_ref) {
      row.orders += 1;
      row.orderValue += c.order_total ?? 0;
      row.orderCallSeconds += c.seconds ?? 0;
    }
    row.minutes += c.billed_minutes ?? 0;
    row.seconds += c.seconds ?? 0;
    row.cost += c.total_cost ?? 0;
    byName.set(name, row);
  }
  return [...byName.values()].sort((a, b) => b.calls - a.calls);
}

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: IST });

export default function AdminCallsPage() {
  const [key, setKey] = useState("");
  const [draft, setDraft] = useState("");
  const [calls, setCalls] = useState<CallCost[] | null>(null);
  // How many days the loaded calls cover (the backend's range, never before 9 Dec), for "orders a day".
  const [rangeDays, setRangeDays] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [dayFrom, setDayFrom] = useState(FIRST_DAY);
  // Empty "To" means up to today; the backend works out today (India time), so the page never reads the clock while
  // it's prerendered.
  const [dayTo, setDayTo] = useState("");
  const [search, setSearch] = useState("");
  const [ordersOnly, setOrdersOnly] = useState(false);
  const [restaurant, setRestaurant] = useState("");

  const load = useCallback(
    async (adminKey: string) => {
      try {
        const params = new URLSearchParams({ day_from: dayFrom });
        if (dayTo) params.set("day_to", dayTo);
        const res = await fetch(`/api/admin/call-costs?${params}`, {
          cache: "no-store",
          headers: { "X-Admin-Key": adminKey },
        });
        const data = await res.json();
        if (!res.ok) {
          setError(data.detail ?? data.error ?? "Couldn't load calls");
          return;
        }
        setError(null);
        setCalls(data.calls);
        if (data.day_from && data.day_to) {
          const span = (Date.parse(data.day_to) - Date.parse(data.day_from)) / 86400000 + 1;
          setRangeDays(Math.max(Math.round(span), 1));
        }
      } catch {
        setError("Couldn't reach the server");
      }
    },
    [dayFrom, dayTo],
  );

  useEffect(() => {
    if (!key) return;
    const first = setTimeout(() => load(key), 0); // now, then every REFRESH_MS
    const timer = setInterval(() => load(key), REFRESH_MS);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [key, load]);

  const restaurants = useMemo(
    () => [...new Set((calls ?? []).map((c) => c.restaurant || "Unknown"))].sort(),
    [calls],
  );

  // The restaurant and dates pick the calls; the summary covers all of them, the search only narrows the rows below.
  const ofRestaurant = useMemo(
    () => (calls ?? []).filter((c) => !restaurant || (c.restaurant || "Unknown") === restaurant),
    [calls, restaurant],
  );
  const summary = useMemo(() => summarise(ofRestaurant), [ofRestaurant]);
  const overall = useMemo(
    () =>
      summary.reduce(
        (all, r) => ({
          ...all,
          calls: all.calls + r.calls,
          orders: all.orders + r.orders,
          orderValue: all.orderValue + r.orderValue,
          orderCallSeconds: all.orderCallSeconds + r.orderCallSeconds,
          minutes: all.minutes + r.minutes,
          seconds: all.seconds + r.seconds,
          cost: all.cost + r.cost,
        }),
        { name: "All restaurants", ...EMPTY },
      ),
    [summary],
  );

  const shown = useMemo(() => {
    const q = search.trim().toUpperCase();
    return ofRestaurant.filter(
      (c) => (!ordersOnly || c.order_ref) && (!q || (c.order_ref ?? "").toUpperCase().includes(q)),
    );
  }, [ofRestaurant, search, ordersOnly]);

  const totals = useMemo(
    () => ({
      seconds: shown.reduce((sum, c) => sum + (c.seconds ?? 0), 0),
      cost: shown.reduce((sum, c) => sum + (c.total_cost ?? 0), 0),
    }),
    [shown],
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    setKey(draft);
  }

  return (
    <div className="mx-auto w-full max-w-4xl space-y-4 p-4">
      <h1 className="text-lg font-semibold">Call cost</h1>

      {/* The key stays in memory only. */}
      <form onSubmit={submit} className="flex gap-2">
        <Input
          type="password"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Admin key"
          aria-label="Admin key"
          autoComplete="off"
        />
        <Button type="submit">Show calls</Button>
      </form>
      {error && <p className="text-sm text-destructive">{error}</p>}

      {key && !error && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Restaurant
              <select
                value={restaurant}
                onChange={(event) => setRestaurant(event.target.value)}
                className="h-9 w-52 rounded-md border border-input bg-transparent px-2 text-sm text-foreground"
              >
                <option value="">All restaurants</option>
                {restaurants.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Search order ID
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="e.g. EQAG6Y"
                className="w-40"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              From
              <Input
                type="date"
                min={FIRST_DAY}
                max={dayTo || undefined}
                value={dayFrom}
                onChange={(event) => setDayFrom(event.target.value || FIRST_DAY)}
                className="w-40"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              To
              <Input
                type="date"
                min={dayFrom}
                value={dayTo}
                onChange={(event) => setDayTo(event.target.value)}
                className="w-40"
              />
            </label>
            <Button variant={ordersOnly ? "default" : "outline"} onClick={() => setOrdersOnly((v) => !v)}>
              Orders only
            </Button>
            <Button variant="ghost" onClick={() => load(key)}>
              Refresh
            </Button>
          </div>

          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Restaurant</TableHead>
                  <TableHead className="text-right">Calls</TableHead>
                  <TableHead className="text-right">Orders placed</TableHead>
                  <TableHead className="text-right">Orders a day</TableHead>
                  <TableHead className="text-right">Avg order</TableHead>
                  <TableHead className="text-right">Order call</TableHead>
                  <TableHead className="text-right">Agent minutes</TableHead>
                  <TableHead className="text-right">Time saved</TableHead>
                  <TableHead className="text-right">Cost</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {summary.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={9} className="text-muted-foreground">No calls.</TableCell>
                  </TableRow>
                )}
                {[...summary, ...(summary.length > 1 ? [overall] : [])].map((r) => (
                  <TableRow key={r.name} className={`tabular-nums ${r === overall ? "font-semibold" : ""}`}>
                    <TableCell>{r.name}</TableCell>
                    <TableCell className="text-right">{r.calls}</TableCell>
                    <TableCell className="text-right">{r.orders}</TableCell>
                    <TableCell className="text-right">{(r.orders / rangeDays).toFixed(1)}</TableCell>
                    <TableCell className="text-right">{r.orders ? rupees(r.orderValue / r.orders) : "—"}</TableCell>
                    <TableCell className="text-right">{r.orders ? duration(r.orderCallSeconds / r.orders) : "—"}</TableCell>
                    <TableCell className="text-right">{r.minutes}</TableCell>
                    <TableCell className="text-right">{duration(r.seconds)}</TableCell>
                    <TableCell className="text-right">{rupees(r.cost)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-xs text-muted-foreground">
            Orders a day: over the {rangeDays} day{rangeDays === 1 ? "" : "s"} shown. Avg order: the bill incl. GST. Order
            call: how long a call that placed an order takes, on average. Time saved: how long the agent was on the phone
            instead of the restaurant&apos;s staff. Agent minutes are the
            billed minutes (each started minute). Cost is without GST.
          </p>

          <p className="text-sm">
            <span className="font-semibold">{shown.length}</span> call{shown.length === 1 ? "" : "s"} ·{" "}
            <span className="font-semibold">{totals.seconds}</span> seconds · total{" "}
            <span className="font-semibold">{rupees(totals.cost)}</span>
            <span className="text-muted-foreground"> (without GST)</span>
          </p>

          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead>Order ID</TableHead>
                  <TableHead className="text-right">Seconds</TableHead>
                  <TableHead>Agent</TableHead>
                  <TableHead>Telephony</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {calls === null && (
                  <TableRow>
                    <TableCell colSpan={6} className="text-muted-foreground">Loading…</TableCell>
                  </TableRow>
                )}
                {calls !== null && shown.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={6} className="text-muted-foreground">No calls.</TableCell>
                  </TableRow>
                )}
                {shown.map((c) => (
                  <TableRow key={c.id} className="tabular-nums">
                    <TableCell className="whitespace-nowrap">{when(c.started_at)}</TableCell>
                    <TableCell className="font-mono">{c.order_ref ?? <span className="text-muted-foreground">No order</span>}</TableCell>
                    <TableCell className="text-right">{c.seconds ?? "—"}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      {c.agent_cost == null
                        ? "—"
                        : `${c.billed_minutes} min × ${rupees(c.agent_rate)} = ${rupees(c.agent_cost)}`}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      {c.telephony_cost == null
                        ? "—"
                        : c.channel === "browser"
                          ? "Browser call: ₹0.00"
                          : `${c.telephony_pulses} pulses × ${rupees(c.pulse_rate)} = ${rupees(c.telephony_cost)}`}
                    </TableCell>
                    <TableCell className="text-right font-semibold">{rupees(c.total_cost)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </div>
  );
}
