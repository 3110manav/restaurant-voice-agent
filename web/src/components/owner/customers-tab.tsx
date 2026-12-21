"use client";

import { useCallback, useMemo, useState } from "react";

import { useUrlState } from "@/hooks/use-url-state";

import { usePolled } from "@/components/owner/pilot-tabs";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  fetchCustomerHistory,
  listCustomers,
  type Customer,
  type CustomerHistory,
  type OwnerRestaurant,
} from "@/lib/owner-api";
import { formatPrice, formatTime } from "@/lib/utils";

type Sort = "recent" | "orders" | "spent";

const CHANNEL: Record<string, string> = { call: "Call", whatsapp: "WhatsApp", web: "Web", table: "Table" };
const channelLabel = (c: string) => CHANNEL[c] ?? c;
const statusLabel = (s: string | null) => (s ? s.replace(/_/g, " ") : "placed");

function toCsv(rows: Customer[]): string {
  const cell = (value: string | number | boolean | null) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  const header = ["Name", "Phone", "Orders", "Spent", "Ordered by", "First seen", "Last seen", "Last address"];
  const lines = rows.map((c) =>
    [c.name, c.phone, c.orders, c.spent, c.channels.map(channelLabel).join(" "), c.first_seen_at, c.last_seen_at, c.last_address]
      .map(cell)
      .join(",")
  );
  return [header.map(cell).join(","), ...lines].join("\n");
}

export function CustomersTab({ restaurant }: { restaurant: OwnerRestaurant }) {
  const load = useCallback(() => listCustomers(restaurant.id), [restaurant.id]);
  const { data, error } = usePolled<Customer[]>(load, 0);
  const [query, setQuery] = useUrlState<string>("customer_search", "");
  const [sort, setSort] = useUrlState<Sort>("customer_sort", "recent", ["recent", "orders", "spent"]);
  const [open, setOpen] = useState<Customer | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const digits = q.replace(/\D/g, "");
    const rows = (data ?? []).filter(
      (c) => !q || (digits && c.phone.includes(digits)) || (c.name ?? "").toLowerCase().includes(q)
    );
    if (sort === "orders") return [...rows].sort((a, b) => b.orders - a.orders);
    if (sort === "spent") return [...rows].sort((a, b) => b.spent - a.spent);
    return rows;
  }, [data, query, sort]);

  const returning = (data ?? []).filter((c) => c.orders > 1).length;

  function exportCsv() {
    const blob = new Blob(["﻿" + toCsv(data ?? [])], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${restaurant.slug}-customers.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (open) {
    return <CustomerDetail restaurantId={restaurant.id} customer={open} onBack={() => setOpen(null)} />;
  }

  return (
    <div className="flex flex-col gap-3">
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Your customers</h2>
          <p className="text-sm text-muted-foreground">
            Everyone who ordered by call, WhatsApp or the web, by phone number
            {data ? `: ${data.length} customers, ${returning} ordered more than once.` : "."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Input
            aria-label="Search customers"
            placeholder="Search name or number"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="h-9 w-52"
          />
          <select
            aria-label="Sort customers"
            value={sort}
            onChange={(e) => setSort(e.target.value as Sort)}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            <option value="recent">Most recent</option>
            <option value="orders">Most orders</option>
            <option value="spent">Highest spend</option>
          </select>
          <Button variant="outline" className="h-9" disabled={!data?.length} onClick={exportCsv}>
            Export CSV
          </Button>
        </div>
      </div>
      <div className="overflow-x-auto rounded-lg border">
        <Table className="min-w-[860px] table-fixed [&_td]:break-words [&_td]:whitespace-normal">
          <TableHeader>
            <TableRow>
              <TableHead className="w-[200px]">Customer</TableHead>
              <TableHead className="w-[80px] text-right">Orders</TableHead>
              <TableHead className="w-[110px] text-right">Spent</TableHead>
              <TableHead className="w-[130px]">Ordered by</TableHead>
              <TableHead className="w-[140px]">Last order</TableHead>
              <TableHead>Last address</TableHead>
              <TableHead className="w-[110px]">
                <span className="sr-only">Open</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7} className="text-center text-muted-foreground">
                  {data ? (query ? "No customer matches." : "No customers yet.") : "Loading…"}
                </TableCell>
              </TableRow>
            ) : (
              shown.map((c) => (
                <TableRow key={c.key} className="cursor-pointer" onClick={() => setOpen(c)}>
                  <TableCell>
                    <div className="font-medium">{c.name ?? "Name not given"}</div>
                    <div className="font-mono text-xs text-muted-foreground">{c.phone}</div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {c.orders}
                    {c.table_visits ? <div className="text-xs text-muted-foreground">+{c.table_visits} table</div> : null}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatPrice(c.spent)}</TableCell>
                  <TableCell className="text-xs">{c.channels.map(channelLabel).join(", ") || "—"}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">{c.last_seen_at ? formatTime(c.last_seen_at) : "—"}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">{c.last_address ?? "—"}</TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant="outline" className="h-9" onClick={() => setOpen(c)}>
                      Orders
                    </Button>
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

function CustomerDetail({ restaurantId, customer, onBack }: { restaurantId: string; customer: Customer; onBack: () => void }) {
  const load = useCallback(() => fetchCustomerHistory(restaurantId, customer.key), [customer.key, restaurantId]);
  const { data, error } = usePolled<CustomerHistory>(load, 0);
  const c = data?.customer ?? customer;
  const stats = [
    { label: "Orders", value: String(c.orders) },
    { label: "Spent", value: formatPrice(c.spent) },
    { label: "Average order", value: c.orders ? formatPrice(Math.round(c.spent / c.orders)) : "—" },
    { label: "Customer since", value: c.first_seen_at ? formatTime(c.first_seen_at) : "—" },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Button size="sm" variant="ghost" className="-ml-2 h-8" onClick={onBack}>
            ← All customers
          </Button>
          <h2 className="text-lg font-semibold">{c.name ?? "Name not given"}</h2>
          <p className="font-mono text-sm text-muted-foreground">{c.phone}</p>
        </div>
        <span className="text-sm text-muted-foreground">Orders by {c.channels.map(channelLabel).join(", ") || "—"}</span>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {stats.map((s) => (
          <Card key={s.label}>
            <CardContent className="flex flex-col gap-1">
              <span className="text-xs text-muted-foreground">{s.label}</span>
              <span className="text-lg font-semibold tabular-nums">{s.value}</span>
            </CardContent>
          </Card>
        ))}
      </div>

      {data && data.addresses.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Saved addresses</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 text-sm">
            {data.addresses.map((a, i) => (
              <div key={i} className="break-words">
                {a.line}
                {a.landmark ? <span className="text-muted-foreground"> · near {a.landmark}</span> : null}
                {a.is_default ? <span className="ml-2 text-xs text-muted-foreground">(used last)</span> : null}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Past orders</CardTitle>
          <CardDescription>Newest first</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col">
          {!data ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : data.orders.length === 0 ? (
            <p className="text-sm text-muted-foreground">No orders with this number yet.</p>
          ) : (
            data.orders.map((o) => (
              <div key={o.id} className="flex flex-col gap-1 border-t py-3 text-sm first:border-t-0">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-muted-foreground">
                    {formatTime(o.created_at)} · {channelLabel(o.channel)}
                    {o.fulfilment ? ` · ${o.fulfilment}` : ""}
                    {o.ref ? ` · #${o.ref}` : ""}
                  </span>
                  <span className="font-medium tabular-nums">
                    {formatPrice(o.total)} <span className="text-xs font-normal capitalize text-muted-foreground">· {statusLabel(o.status)}</span>
                  </span>
                </div>
                <div className="break-words">
                  {o.items
                    .map((l) => `${l.quantity} × ${l.name}${l.variant ? ` (${l.variant})` : ""}${l.note ? ` [${l.note}]` : ""}`)
                    .join(", ") || "No items recorded"}
                </div>
                {o.special_requests && <div className="text-xs text-muted-foreground">Note: {o.special_requests}</div>}
                {o.address && <div className="break-words text-xs text-muted-foreground">To: {o.address}</div>}
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
