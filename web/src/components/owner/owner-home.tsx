"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { LoginForm } from "@/components/owner/login-form";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AuthRequiredError,
  createRestaurant,
  fetchHqOverview,
  listRestaurantsWithAccess,
  type HqRestaurant,
  type OwnerRestaurant,
} from "@/lib/owner-api";
import { getSupabase } from "@/lib/supabase";

export function OwnerHome() {
  const { session, loading, configured } = useOwnerSession();

  if (!configured) {
    return (
      <div className="mx-auto max-w-md p-6 text-sm text-muted-foreground">
        The owner portal needs <code>NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
        <code>NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY</code> to be set (see <code>web/.env.example</code>).
      </div>
    );
  }
  if (loading) return <Skeleton className="m-6 h-40 max-w-md" />;
  if (!session) return <LoginForm />;
  return <Dashboard email={session.user.email ?? ""} />;
}

function HqTable({ rows }: { rows: HqRestaurant[] }) {
  const money = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
  return (
    <section className="overflow-hidden rounded-2xl border bg-background shadow-xs">
      <header className="flex items-center justify-between gap-2 border-b px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold">Sarthi HQ · all clients</h2>
          <p className="text-xs text-muted-foreground">Today, India time. Open any restaurant to see its dashboard (read-only).</p>
        </div>
      </header>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-2 font-medium">Restaurant</th>
              <th className="px-4 py-2 text-right font-medium">Orders today</th>
              <th className="px-4 py-2 text-right font-medium">Revenue today</th>
              <th className="px-4 py-2 text-right font-medium">Calls today</th>
              <th className="px-4 py-2 text-right font-medium">7 days</th>
              <th className="px-4 py-2 font-medium">POS</th>
              <th className="px-4 py-2 text-right font-medium">Needs you</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((r) => {
              const pos = r.pos.find((p) => p.status === "live") ?? r.pos[0];
              const issues = r.open_tickets + r.pos_failed + (pos?.last_error ? 1 : 0);
              return (
                <tr key={r.id} className="hover:bg-muted/40">
                  <td className="px-4 py-2.5">
                    <Link href={`/owner/${r.id}`} className="font-medium underline-offset-4 hover:underline">
                      {r.name}
                    </Link>
                    <span className="ml-2 text-xs text-muted-foreground">{r.status}</span>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{r.orders_today}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{money(r.revenue_today)}</td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{r.calls_today}</td>
                  <td className="px-4 py-2.5 text-right text-muted-foreground tabular-nums">
                    {r.orders_7d} · {money(r.revenue_7d)}
                  </td>
                  <td className="px-4 py-2.5 text-xs">
                    {pos ? (
                      <span className="inline-flex items-center gap-1.5">
                        <span className={pos.last_error ? "size-1.5 rounded-full bg-amber-500" : "size-1.5 rounded-full bg-emerald-500"} />
                        {pos.provider} · {pos.status}
                        {pos.store_open === false ? " · closed" : ""}
                      </span>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    {issues ? (
                      <Badge variant="destructive" title={`${r.open_tickets} open tickets, ${r.pos_failed} orders not sent to the POS`}>
                        {issues}
                      </Badge>
                    ) : (
                      <span className="text-xs text-muted-foreground">all good</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Dashboard({ email }: { email: string }) {
  const [restaurants, setRestaurants] = useState<OwnerRestaurant[] | null>(null);
  const [hqRows, setHqRows] = useState<HqRestaurant[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await listRestaurantsWithAccess();
      setRestaurants(data.restaurants.filter((r) => r.role !== "hq"));
      setHqRows(data.hq ? await fetchHqOverview() : null);
      setError(null);
    } catch (err) {
      if (!(err instanceof AuthRequiredError)) setError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    listRestaurantsWithAccess()
      .then(async (data) => {
        if (cancelled) return;
        setRestaurants(data.restaurants.filter((r) => r.role !== "hq"));
        if (data.hq) {
          const rows = await fetchHqOverview();
          if (!cancelled) setHqRows(rows);
        }
      })
      .catch((err: Error) => !cancelled && !(err instanceof AuthRequiredError) && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className={`mx-auto flex min-h-screen flex-col gap-6 p-6 ${hqRows ? "max-w-6xl" : "max-w-3xl"}`}>
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">{hqRows ? "Sarthi" : "Your restaurants"}</h1>
          <p className="text-sm text-muted-foreground">{email}</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => getSupabase().auth.signOut()}>
          Log out
        </Button>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}
      {hqRows && <HqTable rows={hqRows} />}
      {hqRows && <h2 className="text-sm font-semibold text-muted-foreground">Restaurants you belong to</h2>}

      {restaurants === null ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {restaurants.map((r) => (
            <Card key={r.id}>
              <CardHeader>
                <CardTitle className="flex items-center justify-between gap-2">
                  {r.name}
                  <Badge variant="outline" className="capitalize">
                    {r.role}
                  </Badge>
                </CardTitle>
                <CardDescription>{r.cuisine ?? "Restaurant"}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                <Link href={`/owner/${r.id}`} className={buttonVariants({ size: "sm" })}>
                  Open console
                </Link>
                <Link href={`/r/${r.slug}`} className={buttonVariants({ size: "sm", variant: "outline" })}>
                  Customer page
                </Link>
              </CardContent>
            </Card>
          ))}
          {restaurants.length === 0 && (
            <p className="text-sm text-muted-foreground">No restaurants yet — create your first one below.</p>
          )}
        </div>
      )}

      <CreateRestaurant onCreated={load} />
    </div>
  );
}

function CreateRestaurant({ onCreated }: { onCreated: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [starter, setStarter] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<OwnerRestaurant | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setCreated(null);
    try {
      const result = await createRestaurant({ name, cuisine: cuisine || undefined, starter_menu: starter });
      setCreated(result.restaurant);
      setName("");
      setCuisine("");
      await onCreated();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Add a restaurant</CardTitle>
        <CardDescription>
          It goes live immediately at its own link, with its own waiter. Start from a sample menu to try it right away.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input required placeholder="Restaurant name" value={name} onChange={(e) => setName(e.target.value)} />
            <Input placeholder="Cuisine (e.g. Punjabi, Pizza)" value={cuisine} onChange={(e) => setCuisine(e.target.value)} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={starter} onChange={(e) => setStarter(e.target.checked)} />
            Start with a sample menu (12 dishes, with descriptions)
          </label>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={busy || !name.trim()}>
              {busy ? "Setting things up…" : "Create restaurant"}
            </Button>
            {created && (
              <Link href={`/owner/${created.id}`} className="text-sm underline underline-offset-4">
                {created.name} is live — open its console
              </Link>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
