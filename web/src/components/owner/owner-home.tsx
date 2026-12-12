"use client";

import { ArrowRight, ArrowUpRight, Check, ClipboardCheck, FileSignature, Info, Plus, Users } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { LoginForm } from "@/components/owner/login-form";
import { RestaurantTile, SarthiTopBar } from "@/components/owner/owner-chrome";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { isHexColor, readableOn } from "@/lib/brand";
import { OWNER_FEATURES } from "@/lib/features";
import { guestPageUrl } from "@/lib/merchant-host";
import {
  AuthRequiredError,
  createRestaurant,
  fetchHqOverview,
  listRestaurantsWithAccess,
  type HqRestaurant,
  type OwnerRestaurant,
} from "@/lib/owner-api";
import { cn } from "@/lib/utils";

/** The Sarthi wheel turning, while the session is checked. */
function BrandLoader() {
  return (
    <div className="theme-sarthi flex min-h-dvh items-center justify-center bg-ivory">
      <SarthiMark variant="light" className="sarthi-spin-slow size-12 [animation-duration:2.4s]" title="Loading" />
    </div>
  );
}

export function OwnerHome() {
  const { session, loading, configured } = useOwnerSession();

  if (!configured) {
    return (
      <div className="theme-sarthi mx-auto max-w-md p-6 text-sm text-muted-foreground">
        The owner portal needs <code>NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
        <code>NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY</code> to be set (see <code>web/.env.example</code>).
      </div>
    );
  }
  if (loading) return <BrandLoader />;
  if (!session) return <LoginForm />;
  return <Dashboard email={session.user.email ?? ""} />;
}

/** Sarthi HQ's way into onboarding: the pipeline, a new restaurant, the team list and the agreement template. */
const HQ_LINKS = [
  { href: "/team", label: "Onboarding", hint: "Verify, send agreements, go live", icon: ClipboardCheck },
  { href: "/team/hq/members", label: "Team", hint: "Who can sign in, and their restaurants", icon: Users },
  { href: "/team/hq/agreement", label: "Agreement template", hint: "The starting text for every restaurant", icon: FileSignature },
];

function HqActions() {
  return (
    <section aria-label="Sarthi HQ tools" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Link
        href="/team/new"
        className="group flex items-center gap-4 rounded-[14px] bg-charcoal p-4 sm:flex-col sm:items-start sm:justify-between sm:gap-6 sm:p-5 text-white transition-transform active:scale-[0.99] focus-visible:ring-2 focus-visible:ring-saffron focus-visible:ring-offset-2 focus-visible:outline-none"
      >
        <span className="flex size-10 shrink-0 items-center justify-center rounded-[10px] bg-saffron text-charcoal">
          <Plus className="size-5" aria-hidden="true" />
        </span>
        <span>
          <span className="block text-base font-bold">Onboard a restaurant</span>
          <span className="block text-sm text-ink-soft">The same form the field team uses</span>
        </span>
      </Link>
      {HQ_LINKS.map(({ href, label, hint, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          className="group flex items-center gap-4 rounded-[14px] border border-line bg-white p-4 sm:flex-col sm:items-start sm:justify-between sm:gap-6 sm:p-5 transition-[border-color,box-shadow] hover:border-saffron-deep/40 hover:shadow-[0_20px_50px_-30px_rgb(28_28_30/0.3)] focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none"
        >
          <span className="flex size-10 shrink-0 items-center justify-center rounded-[10px] bg-charcoal">
            <Icon className="size-5 text-saffron" aria-hidden="true" />
          </span>
          <span>
            <span className="flex items-center gap-1.5 text-base font-bold text-ink">
              {label} <ArrowRight className="size-4 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden="true" />
            </span>
            <span className="block text-sm text-ink-muted">{hint}</span>
          </span>
        </Link>
      ))}
    </section>
  );
}

function HqTable({ rows }: { rows: HqRestaurant[] }) {
  const money = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
  return (
    <section className="overflow-hidden rounded-[14px] border border-line bg-white">
      <header className="flex items-center justify-between gap-2 border-b border-line px-5 py-4">
        <div>
          <h2 className="text-sm font-bold">Sarthi HQ · all clients</h2>
          <p className="text-xs text-ink-muted">Today, India time. Open any restaurant to see its dashboard (read-only).</p>
        </div>
      </header>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-ivory text-left text-xs text-ink-muted">
            <tr>
              <th className="px-5 py-2.5 font-semibold">Restaurant</th>
              <th className="px-4 py-2.5 text-right font-semibold">Orders today</th>
              <th className="px-4 py-2.5 text-right font-semibold">Revenue today</th>
              <th className="px-4 py-2.5 text-right font-semibold">Calls today</th>
              <th className="px-4 py-2.5 text-right font-semibold">7 days</th>
              <th className="px-4 py-2.5 font-semibold">POS</th>
              <th className="px-5 py-2.5 text-right font-semibold">Needs you</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((r) => {
              const pos = r.pos.find((p) => p.status === "live") ?? r.pos[0];
              const issues = r.open_tickets + r.pos_failed + (pos?.last_error ? 1 : 0);
              return (
                <tr key={r.id} className="hover:bg-ivory/60">
                  <td className="px-5 py-3">
                    <Link href={`/owner/${r.id}`} className="font-semibold underline-offset-4 hover:underline">
                      {r.name}
                    </Link>
                    <span className="ml-2 text-xs text-ink-muted">{r.status}</span>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">{r.orders_today}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{money(r.revenue_today)}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{r.calls_today}</td>
                  <td className="px-4 py-3 text-right text-ink-muted tabular-nums">
                    {r.orders_7d} · {money(r.revenue_7d)}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    {pos ? (
                      <span className="inline-flex items-center gap-1.5">
                        <span className={pos.last_error ? "size-1.5 rounded-full bg-amber-500" : "size-1.5 rounded-full bg-emerald-500"} />
                        {pos.provider} · {pos.status}
                        {pos.store_open === false ? " · closed" : ""}
                      </span>
                    ) : (
                      <span className="text-ink-muted">—</span>
                    )}
                  </td>
                  <td className="px-5 py-3 text-right">
                    {issues ? (
                      <Badge variant="destructive" title={`${r.open_tickets} open tickets, ${r.pos_failed} orders not sent to the POS`}>
                        {issues}
                      </Badge>
                    ) : (
                      <span className="text-xs text-ink-muted">all good</span>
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

function RestaurantCard({ r }: { r: OwnerRestaurant }) {
  const accent = isHexColor(r.accent_color) ? r.accent_color : "#1c1c1e";
  return (
    <article className="group flex flex-col rounded-[14px] border border-line bg-white p-6 transition-[border-color,box-shadow] duration-300 hover:border-saffron-deep/40 hover:shadow-[0_20px_50px_-30px_rgb(28_28_30/0.3)]">
      <div className="flex items-start gap-4">
        <RestaurantTile name={r.name} color={accent} textColor={readableOn(accent)} className="size-12 text-xl" />
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-lg font-bold tracking-[-0.01em] text-ink">{r.name}</h3>
          <p className="truncate text-sm text-ink-muted">{r.cuisine ?? "Restaurant"}</p>
        </div>
        <span className="rounded-full bg-ivory px-2.5 py-1 text-xs font-semibold text-ink capitalize ring-1 ring-line">{r.role}</span>
      </div>
      <div className="mt-5 flex items-center gap-2 text-xs text-ink-muted">
        <span className={cn("size-2 rounded-full", r.status === "live" ? "bg-saffron" : "bg-line")} />
        {r.status === "live" ? `Live · ${r.agent_name} is answering` : "Draft · not taking calls yet"}
        {r.nda?.pending_version && (
          <Link
            href={`/owner/${r.id}`}
            className="ml-auto rounded-full bg-saffron/15 px-2.5 py-1 font-semibold text-accent-text ring-1 ring-saffron/40"
          >
            Agreement to sign
          </Link>
        )}
      </div>
      <div className="mt-6 flex flex-wrap gap-2">
        <Link
          href={`/owner/${r.id}`}
          className="inline-flex h-10 items-center gap-2 rounded-full bg-charcoal px-4 text-sm font-semibold text-white transition-colors hover:bg-black focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:ring-offset-2 focus-visible:outline-none"
        >
          Open dashboard <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
        {OWNER_FEATURES.guestPageLink && (
          <Link
            href={guestPageUrl(r.slug, { rootDomain: process.env.NEXT_PUBLIC_MERCHANT_DOMAIN })}
            target="_blank"
            className="inline-flex h-10 items-center gap-1.5 rounded-full border border-line px-4 text-sm font-semibold text-ink transition-colors hover:bg-ivory focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none"
          >
            Guest page <ArrowUpRight className="size-4" aria-hidden="true" />
          </Link>
        )}
      </div>
    </article>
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

  const firstVisit = restaurants !== null && restaurants.length === 0 && !hqRows;

  return (
    <div className="theme-sarthi min-h-dvh bg-ivory">
      <SarthiTopBar email={email} />

      <main className={cn("mx-auto flex w-full flex-col gap-8 px-4 py-10 sm:px-6 sm:py-14", hqRows ? "max-w-6xl" : "max-w-5xl")}>
        <div>
          <p className="text-xs font-bold tracking-[0.18em] text-accent-text uppercase">{hqRows ? "Sarthi HQ" : "Your restaurants"}</p>
          <h1 className="mt-3 text-4xl font-extrabold tracking-[-0.035em] text-ink">
            {firstVisit ? "Let's set up your restaurant" : "Welcome back"}
          </h1>
          <p className="mt-2 text-base text-ink-muted">
            {firstVisit
              ? "Add your restaurant below. It gets its own dashboard, menu and AI agent."
              : "Open a dashboard to see tonight's calls and orders, or update the menu."}
          </p>
        </div>

        {error && (
          <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </p>
        )}
        {hqRows && <HqActions />}
        {hqRows && <HqTable rows={hqRows} />}
        {hqRows && restaurants && restaurants.length > 0 && <h2 className="text-sm font-bold text-ink-muted">Restaurants you belong to</h2>}

        {restaurants === null ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <Skeleton className="h-48 rounded-[14px]" />
            <Skeleton className="h-48 rounded-[14px]" />
          </div>
        ) : (
          restaurants.length > 0 && (
            <div className="grid gap-4 sm:grid-cols-2">
              {restaurants.map((r) => (
                <RestaurantCard key={r.id} r={r} />
              ))}
            </div>
          )
        )}

        {/* HQ onboards through /team (the shortcuts above); this self-serve form would make HQ the owner. */}
        {!hqRows && <CreateRestaurant email={email} onCreated={load} highlight={firstVisit} />}
      </main>
    </div>
  );
}

function CreateRestaurant({ email, onCreated, highlight }: { email: string; onCreated: () => Promise<void>; highlight: boolean }) {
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

  const inputClass =
    "h-12 w-full rounded-xl border border-line bg-white px-4 text-base text-ink outline-none transition-[border-color,box-shadow] placeholder:text-ink-muted/60 focus:border-saffron-deep focus:ring-4 focus:ring-saffron/20";

  return (
    <section
      aria-labelledby="add-restaurant"
      className={cn(
        "grid overflow-hidden rounded-[20px] border bg-white lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]",
        highlight ? "border-saffron-deep/40 shadow-[0_30px_80px_-40px_rgb(185_119_14/0.45)]" : "border-line"
      )}
    >
      <div className="relative isolate overflow-hidden bg-charcoal p-7 text-white sm:p-9">
        <div aria-hidden="true" className="absolute -right-24 -bottom-24 -z-10 opacity-[0.08]">
          <SarthiMark variant="dark" className="size-72" title="" />
        </div>
        <span className="flex size-10 items-center justify-center rounded-[14px] bg-white/10">
          <Plus className="size-5 text-saffron" aria-hidden="true" />
        </span>
        <h2 id="add-restaurant" className="mt-6 text-2xl font-extrabold tracking-[-0.02em]">
          Add a restaurant
        </h2>
        <p className="mt-2 text-base leading-relaxed text-ink-soft">
          It gets its own dashboard, menu and AI agent straight away. Start from a sample menu to try it right now, and swap
          in your real menu after.
        </p>
        <ul className="mt-6 flex flex-col gap-2.5">
          {[
            ...(OWNER_FEATURES.guestPageLink ? ["Its own guest page and link"] : []),
            "An AI agent that knows the menu",
            "Edit dishes and prices any time",
          ].map((point) => (
            <li key={point} className="flex items-center gap-2.5 text-sm text-white">
              <Check className="size-4 text-saffron" aria-hidden="true" /> {point}
            </li>
          ))}
        </ul>
      </div>

      <form onSubmit={submit} className="flex flex-col gap-5 p-7 sm:p-9">
        <div className="grid gap-5 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="restaurant-name" className="text-sm font-semibold text-ink">
              Restaurant name
            </label>
            <input id="restaurant-name" required placeholder="e.g. Spice Route Kitchen" value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="restaurant-cuisine" className="text-sm font-semibold text-ink">
              Cuisine <span className="font-normal text-ink-muted">(optional)</span>
            </label>
            <input id="restaurant-cuisine" placeholder="e.g. Punjabi, Pizza" value={cuisine} onChange={(e) => setCuisine(e.target.value)} className={inputClass} />
          </div>
        </div>

        <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-line bg-ivory/60 px-4 py-3.5">
          <span>
            <span className="block text-sm font-semibold text-ink">Start with a sample menu</span>
            <span className="block text-xs text-ink-muted">12 dishes with descriptions, so you can try it right away.</span>
          </span>
          <span className="relative inline-flex shrink-0">
            <input type="checkbox" checked={starter} onChange={(e) => setStarter(e.target.checked)} className="peer sr-only" />
            <span className="h-6 w-11 rounded-full bg-line transition-colors peer-checked:bg-charcoal peer-focus-visible:ring-2 peer-focus-visible:ring-saffron-deep peer-focus-visible:ring-offset-2" />
            <span className="absolute top-0.5 left-0.5 size-5 rounded-full bg-white shadow transition-transform peer-checked:translate-x-5 peer-checked:bg-saffron" />
          </span>
        </label>

        <div className="flex gap-3 rounded-xl border border-line px-4 py-3">
          <Info className="mt-0.5 size-4 shrink-0 text-saffron-deep" aria-hidden="true" />
          <p className="text-sm leading-relaxed text-ink-muted">
            This restaurant will be linked to <span className="font-semibold break-all text-ink">{email}</span>. It can&apos;t be
            moved to another email later, so make sure this is your restaurant&apos;s own email.
          </p>
        </div>

        {error && (
          <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-4">
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="inline-flex h-12 cursor-pointer items-center gap-2 rounded-full bg-saffron px-6 text-[15px] font-semibold text-charcoal transition-[transform,background-color] hover:bg-[#ffb43d] active:scale-[0.98] focus-visible:ring-2 focus-visible:ring-charcoal focus-visible:ring-offset-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy ? "Setting things up…" : "Create restaurant"}
            {!busy && <ArrowRight className="size-4" aria-hidden="true" />}
          </button>
          {created && (
            <Link
              href={`/owner/${created.id}`}
              className="inline-flex items-center gap-2 text-sm font-semibold text-accent-text underline-offset-4 hover:underline"
            >
              <Check className="size-4" aria-hidden="true" /> {created.name} is ready. Open its dashboard
            </Link>
          )}
        </div>
      </form>
    </section>
  );
}
