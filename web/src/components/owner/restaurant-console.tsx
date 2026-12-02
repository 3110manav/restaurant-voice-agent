"use client";

import {
  Bot,
  ChevronDown,
  ExternalLink,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  type LucideIcon,
  MessagesSquare,
  PhoneCall,
  Receipt,
  Settings2,
  ShieldCheck,
  ShoppingCart,
  Table2,
  UsersRound,
  UtensilsCrossed,
  ClipboardList,
  CalendarClock,
  BarChart3,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { OrdersTab, RequestsTab } from "@/components/owner/activity-tabs";
import { AgentSettingsTab } from "@/components/owner/agent-settings";
import { CallLogTab } from "@/components/owner/call-log-tab";
import { CallsBoardTab, DroppedCartsTab } from "@/components/owner/calls-board";
import { ConversationsTab } from "@/components/owner/conversations-tab";
import { LoginForm } from "@/components/owner/login-form";
import { MenuEditor } from "@/components/owner/menu-editor";
import { OverviewTab } from "@/components/owner/overview-tab";
import { CustomersTab, ReportTab, TonightTab } from "@/components/owner/pilot-tabs";
import { SettingsTab } from "@/components/owner/settings-tab";
import { SupportTab } from "@/components/owner/support-tab";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { Skeleton } from "@/components/ui/skeleton";
import { isHexColor, readableOn } from "@/lib/brand";
import {
  AuthRequiredError,
  fetchOwnerMenu,
  fetchPosInfo,
  listRestaurantsWithAccess,
  type OwnerMenu,
  type OwnerRestaurant,
  type PosInfo,
} from "@/lib/owner-api";
import { getSupabase } from "@/lib/supabase";
import { cn } from "@/lib/utils";

type Section = { key: string; label: string; icon: LucideIcon; group: string; table?: boolean; managers?: boolean };

const ALL_SECTIONS: Section[] = [
  { key: "overview", label: "Overview", icon: LayoutDashboard, group: "Today" },
  { key: "board", label: "Orders & calls", icon: Receipt, group: "Today" },
  { key: "callbacks", label: "Support", icon: LifeBuoy, group: "Today" },
  { key: "dropped", label: "Dropped carts", icon: ShoppingCart, group: "Today" },
  { key: "tonight", label: "Tonight", icon: CalendarClock, group: "Today", table: true },
  { key: "calls", label: "Call log", icon: PhoneCall, group: "Insights", managers: true },
  { key: "conversations", label: "Conversations", icon: MessagesSquare, group: "Insights", table: true, managers: true },
  { key: "customers", label: "Customers", icon: UsersRound, group: "Insights", table: true, managers: true },
  { key: "report", label: "Monthly report", icon: BarChart3, group: "Insights", table: true },
  { key: "orders", label: "Orders", icon: ClipboardList, group: "Insights", table: true },
  { key: "requests", label: "Table requests", icon: Table2, group: "Insights", table: true },
  { key: "menu", label: "Menu", icon: UtensilsCrossed, group: "Restaurant", managers: true },
  { key: "agent", label: "AI agent", icon: Bot, group: "Restaurant", managers: true },
  { key: "settings", label: "Settings", icon: Settings2, group: "Restaurant", managers: true },
];

// The table-QR pilot is parked while the product is phone ordering; build with NEXT_PUBLIC_TABLE_PILOT=1 to bring its tabs back.
const TABLE_PILOT = process.env.NEXT_PUBLIC_TABLE_PILOT === "1";
const SECTIONS = ALL_SECTIONS.filter((s) => TABLE_PILOT || !s.table);
const GROUPS = ["Today", "Insights", "Restaurant"];

export function RestaurantConsole({ id }: { id: string }) {
  const { session, loading, configured } = useOwnerSession();
  if (!configured) return <p className="p-6 text-sm text-muted-foreground">Supabase isn&apos;t configured for the portal.</p>;
  if (loading) return <Skeleton className="m-6 h-40" />;
  if (!session) return <LoginForm />;
  return <Console id={id} email={session.user.email ?? ""} />;
}

function ago(iso: string | null): string {
  if (!iso) return "never";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`;
}

/** Is the menu and stock in step with the restaurant's POS? Shown in the header, always. */
function PosPill({ pos }: { pos: PosInfo }) {
  const name = pos.provider === "petpooja" ? "Petpooja" : pos.provider;
  const healthy = !pos.last_error && pos.menu_sync_state !== "failed";
  return (
    <div
      className="flex items-center gap-2 rounded-full border bg-background px-3 py-1.5 text-xs shadow-xs"
      title={pos.last_error ?? undefined}
    >
      <span className="relative flex size-2">
        {healthy && <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-60" />}
        <span className={cn("relative inline-flex size-2 rounded-full", healthy ? "bg-emerald-500" : "bg-amber-500")} />
      </span>
      <span className="font-medium">{name}</span>
      <span className="text-muted-foreground">
        {healthy ? `menu synced ${ago(pos.last_menu_sync_at)}` : "needs attention"}
        {pos.store_open === false ? " · store closed" : ""}
        {pos.environment === "sandbox" ? " · sandbox" : ""}
      </span>
    </div>
  );
}

function Switcher({ current, restaurants }: { current: OwnerRestaurant; restaurants: OwnerRestaurant[] }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  if (restaurants.length <= 1) return null;
  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 rounded-lg border bg-background px-2.5 py-1.5 text-left text-xs text-muted-foreground hover:text-foreground"
        aria-expanded={open}
      >
        Switch restaurant <ChevronDown className="size-3.5" aria-hidden />
      </button>
      {open && (
        <ul className="absolute z-30 mt-1 max-h-80 w-full overflow-y-auto rounded-lg border bg-popover p-1 shadow-lg">
          {restaurants.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  router.push(`/owner/${r.id}`);
                }}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted",
                  r.id === current.id && "font-medium"
                )}
              >
                <span className="truncate">{r.name}</span>
                {r.role === "hq" && <span className="text-[10px] text-muted-foreground">HQ</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Console({ id, email }: { id: string; email: string }) {
  const [menu, setMenu] = useState<OwnerMenu | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [section, setSection] = useState("overview");
  const [pos, setPos] = useState<PosInfo | null>(null);
  const [restaurants, setRestaurants] = useState<OwnerRestaurant[]>([]);

  const reload = useCallback(async () => {
    try {
      setMenu(await fetchOwnerMenu(id));
      setError(null);
    } catch (err) {
      if (!(err instanceof AuthRequiredError)) setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    fetchOwnerMenu(id)
      .then((m) => !cancelled && setMenu(m))
      .catch((err: Error) => !cancelled && !(err instanceof AuthRequiredError) && setError(err.message));
    fetchPosInfo(id)
      .then((p) => !cancelled && setPos(p))
      .catch(() => undefined);
    listRestaurantsWithAccess()
      .then((r) => !cancelled && setRestaurants(r.restaurants))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [id]);

  // Stock and prices change from the POS at any time: while the menu is open, look again every 15 seconds.
  useEffect(() => {
    if (section !== "menu") return;
    const timer = setInterval(() => {
      fetchOwnerMenu(id).then(setMenu).catch(() => undefined);
      fetchPosInfo(id).then(setPos).catch(() => undefined);
    }, 15000);
    return () => clearInterval(timer);
  }, [section, id]);

  if (error) {
    return (
      <div className="mx-auto max-w-md p-6 text-sm">
        <p className="text-destructive">{error}</p>
        <Link href="/owner" className="mt-3 inline-block underline underline-offset-4">
          Back to your restaurants
        </Link>
      </div>
    );
  }
  if (!menu) {
    return (
      <div className="flex min-h-screen">
        <Skeleton className="hidden h-screen w-64 rounded-none lg:block" />
        <div className="flex-1 space-y-4 p-8">
          <Skeleton className="h-10 w-72" />
          <Skeleton className="h-32" />
          <Skeleton className="h-72" />
        </div>
      </div>
    );
  }

  const { restaurant } = menu;
  const hq = restaurant.role === "hq";
  const isManager = restaurant.role === "owner" || restaurant.role === "manager";
  const canView = isManager || hq; // HQ sees everything an owner sees, read-only
  const accent = isHexColor(restaurant.accent_color) ? restaurant.accent_color : "#1c1917";
  const current = SECTIONS.find((s) => s.key === section) ?? SECTIONS[0];
  const posName = pos ? (pos.provider === "petpooja" ? "Petpooja" : pos.provider) : null;
  const restricted = current.managers && !canView;

  const nav = (
    <nav aria-label="Console sections" className="flex flex-col gap-5">
      {GROUPS.map((group) => (
        <div key={group}>
          <p className="mb-1.5 px-2.5 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{group}</p>
          <ul className="flex flex-col gap-0.5">
            {SECTIONS.filter((s) => s.group === group).map((s) => {
              const Icon = s.icon;
              const active = s.key === current.key;
              return (
                <li key={s.key}>
                  <button
                    type="button"
                    onClick={() => setSection(s.key)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors",
                      active
                        ? "bg-foreground/[0.06] font-medium text-foreground"
                        : "text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground"
                    )}
                  >
                    <Icon className="size-4" style={active ? { color: accent } : undefined} aria-hidden />
                    {s.label}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-muted/40">
      {/* Sidebar (desktop) */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r bg-background lg:flex">
        <div className="flex items-center gap-3 px-4 pt-5 pb-4">
          <div
            aria-hidden
            className="flex size-10 shrink-0 items-center justify-center rounded-xl text-lg font-semibold shadow-sm"
            style={{ background: accent, color: readableOn(accent) }}
          >
            {restaurant.name.trim().charAt(0).toUpperCase()}
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm leading-tight font-semibold">{restaurant.name}</p>
            <p className="truncate text-xs text-muted-foreground">
              {restaurant.agent_name} · {restaurant.status === "live" ? "Live" : "Draft"}
            </p>
          </div>
        </div>
        <div className="px-3 pb-4">
          <Switcher current={restaurant} restaurants={restaurants} />
        </div>
        <div className="flex-1 overflow-y-auto px-3">{nav}</div>
        <div className="space-y-1 border-t p-3 text-sm">
          <Link
            href={`/r/${restaurant.slug}`}
            target="_blank"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground"
          >
            <ExternalLink className="size-4" aria-hidden /> Guest page
          </Link>
          <Link
            href="/owner"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground"
          >
            <LayoutDashboard className="size-4" aria-hidden /> All restaurants
          </Link>
          <button
            type="button"
            onClick={() => getSupabase().auth.signOut()}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground"
          >
            <LogOut className="size-4" aria-hidden /> Log out
          </button>
          <p className="truncate px-2.5 pt-1 text-[11px] text-muted-foreground">{email}</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {hq && (
          <div className="flex items-center gap-2 bg-stone-900 px-6 py-2 text-xs text-stone-100">
            <ShieldCheck className="size-3.5" aria-hidden />
            <span>
              <span className="font-medium">Sarthi HQ view</span> · read-only. Your visit is logged for {restaurant.name}.
            </span>
          </div>
        )}
        <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur">
          <div className="mx-auto flex w-full max-w-[1280px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <div
                aria-hidden
                className="flex size-8 shrink-0 items-center justify-center rounded-lg text-sm font-semibold lg:hidden"
                style={{ background: accent, color: readableOn(accent) }}
              >
                {restaurant.name.trim().charAt(0).toUpperCase()}
              </div>
              <div className="min-w-0">
                <p className="truncate text-xs text-muted-foreground lg:hidden">{restaurant.name}</p>
                <h1 className="truncate text-base font-semibold">{current.label}</h1>
              </div>
            </div>
            {pos && <PosPill pos={pos} />}
          </div>
          {/* Section chips (mobile and tablet) */}
          <div className="flex gap-1 overflow-x-auto px-4 pb-2 lg:hidden">
            {SECTIONS.map((s) => (
              <button
                key={s.key}
                type="button"
                onClick={() => setSection(s.key)}
                className={cn(
                  "shrink-0 rounded-full border px-3 py-1 text-xs",
                  s.key === current.key ? "border-foreground bg-foreground text-background" : "bg-background text-muted-foreground"
                )}
              >
                {s.label}
              </button>
            ))}
          </div>
        </header>

        <main className="mx-auto flex w-full max-w-[1280px] flex-col gap-5 p-4 sm:p-6">
          {restricted ? (
            <p className="text-sm text-muted-foreground">Only owners and managers can see {current.label.toLowerCase()}.</p>
          ) : (
            <>
              {current.key === "overview" && <OverviewTab restaurantId={restaurant.id} restaurantName={restaurant.name} />}
              {current.key === "menu" && <MenuEditor menu={menu} onChanged={reload} readOnly={hq} posName={posName} />}
              {current.key === "board" && <CallsBoardTab restaurantId={restaurant.id} />}
              {current.key === "callbacks" && <SupportTab restaurantId={restaurant.id} />}
              {current.key === "calls" && <CallLogTab restaurantId={restaurant.id} />}
              {current.key === "agent" && <AgentSettingsTab restaurantId={restaurant.id} />}
              {current.key === "dropped" && <DroppedCartsTab restaurantId={restaurant.id} />}
              {current.key === "tonight" && <TonightTab restaurant={restaurant} />}
              {current.key === "orders" && <OrdersTab restaurantId={restaurant.id} />}
              {current.key === "requests" && <RequestsTab restaurantId={restaurant.id} />}
              {current.key === "customers" && <CustomersTab restaurant={restaurant} />}
              {current.key === "conversations" && <ConversationsTab restaurant={restaurant} />}
              {current.key === "report" && <ReportTab restaurant={restaurant} />}
              {current.key === "settings" && <SettingsTab restaurant={restaurant} onChanged={reload} readOnly={hq} />}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
