"use client";

import {
  Bot,
  ChevronDown,
  ExternalLink,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  MoreHorizontal,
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
  FileSignature,
  Pill,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { useUrlState } from "@/hooks/use-url-state";

import { OrdersTab, RequestsTab } from "@/components/owner/activity-tabs";
import { AgreementTab } from "@/components/owner/agreement-tab";
import { AgentSettingsTab } from "@/components/owner/agent-settings";
import { CallLogTab } from "@/components/owner/call-log-tab";
import { CallsBoardTab, DroppedCartsTab } from "@/components/owner/calls-board";
import { ConversationsTab } from "@/components/owner/conversations-tab";
import { LoginForm } from "@/components/owner/login-form";
import { MenuEditor } from "@/components/owner/menu-editor";
import { OrderAlarm } from "@/components/owner/order-alarm";
import { OverviewTab } from "@/components/owner/overview-tab";
import { DeliveryToday } from "@/components/owner/delivery-today";
import { PhoneAlerts } from "@/components/owner/phone-alerts";
import { PharmacyReviewTab } from "@/components/owner/pharmacy-review";
import { SarthiLogo, SarthiMark } from "@/components/brand/sarthi-mark";
import { RestaurantTile, SarthiTopBar } from "@/components/owner/owner-chrome";
import { CustomersTab } from "@/components/owner/customers-tab";
import { ServingTimes } from "@/components/owner/serving-times";
import { ReportTab, TonightTab } from "@/components/owner/pilot-tabs";
import { SettingsTab } from "@/components/owner/settings-tab";
import { SupportTab } from "@/components/owner/support-tab";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { isHexColor, readableOn } from "@/lib/brand";
import { OWNER_FEATURES } from "@/lib/features";
import { guestPageUrl } from "@/lib/merchant-host";
import {
  AuthRequiredError,
  fetchOwnerMenu,
  fetchOwnerNdas,
  fetchPosInfo,
  listRestaurantsWithAccess,
  type OwnerMenu,
  type OwnerRestaurant,
  type PosInfo,
} from "@/lib/owner-api";
import { getSupabase } from "@/lib/supabase";
import { cn } from "@/lib/utils";

type Section = { key: string; label: string; icon: LucideIcon; group: string; table?: boolean; managers?: boolean; pharmacy?: boolean };

const ALL_SECTIONS: Section[] = [
  { key: "pharmacy", label: "WhatsApp orders", icon: Pill, group: "Today", pharmacy: true },
  { key: "overview", label: "Overview", icon: LayoutDashboard, group: "Today" },
  { key: "board", label: "Orders & calls", icon: Receipt, group: "Today" },
  { key: "callbacks", label: "Support", icon: LifeBuoy, group: "Today" },
  { key: "dropped", label: "Dropped carts", icon: ShoppingCart, group: "Today" },
  { key: "tonight", label: "Tonight", icon: CalendarClock, group: "Today", table: true },
  { key: "calls", label: "Call log", icon: PhoneCall, group: "Insights", managers: true },
  { key: "conversations", label: "Conversations", icon: MessagesSquare, group: "Insights", table: true, managers: true },
  { key: "customers", label: "Customers", icon: UsersRound, group: "Insights", managers: true },
  { key: "report", label: "Monthly report", icon: BarChart3, group: "Insights", table: true },
  { key: "orders", label: "Orders", icon: ClipboardList, group: "Insights", table: true },
  { key: "requests", label: "Table requests", icon: Table2, group: "Insights", table: true },
  { key: "menu", label: "Menu", icon: UtensilsCrossed, group: "Restaurant", managers: true },
  { key: "agent", label: "AI agent", icon: Bot, group: "Restaurant", managers: true },
  { key: "settings", label: "Settings", icon: Settings2, group: "Restaurant", managers: true },
  { key: "agreement", label: "Agreement", icon: FileSignature, group: "Restaurant" },
];

// The table-QR pilot is parked while the product is phone ordering; build with NEXT_PUBLIC_TABLE_PILOT=1 to bring its tabs back.
const TABLE_PILOT = process.env.NEXT_PUBLIC_TABLE_PILOT === "1";
const SECTIONS = ALL_SECTIONS.filter((s) => TABLE_PILOT || !s.table);
const GROUPS = ["Today", "Insights", "Restaurant"];

export function RestaurantConsole({ id }: { id: string }) {
  const { session, loading, configured } = useOwnerSession();
  if (!configured) return <p className="p-6 text-sm text-muted-foreground">Supabase isn&apos;t configured for the portal.</p>;
  if (loading) {
    return (
      <div className="theme-sarthi flex min-h-dvh items-center justify-center bg-ivory">
        <SarthiMark variant="light" className="sarthi-spin-slow size-12 [animation-duration:2.4s]" title="Loading" />
      </div>
    );
  }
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

/** Are orders going to the restaurant's POS, and is the menu and stock in step with it? Shown in the header, always. */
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
      {pos.status === "live" && <span className="font-medium text-emerald-600 dark:text-emerald-400">Live</span>}
      {pos.status === "paused" && <span className="font-medium text-amber-600 dark:text-amber-400">Orders paused</span>}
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
        className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-left text-xs text-ink-soft hover:text-white"
        aria-expanded={open}
      >
        Switch restaurant <ChevronDown className="size-3.5" aria-hidden />
      </button>
      {open && (
        <ul className="absolute z-30 mt-1 max-h-80 w-full overflow-y-auto rounded-lg border bg-popover p-1 text-foreground shadow-lg">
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
  // In the address (?tab=board), so a refresh stays on the same tab. "": the first section (a pharmacy's WhatsApp
  // orders, else the overview).
  const [section, setSection] = useUrlState<string>("tab", "");
  const [pos, setPos] = useState<PosInfo | null>(null);
  const [restaurants, setRestaurants] = useState<OwnerRestaurant[]>([]);
  const [nda, setNda] = useState<{ signed: number | null; pending: number | null } | null>(null);

  const loadNda = useCallback(() => {
    fetchOwnerNdas(id)
      .then((list) =>
        setNda({
          signed: list.find((n) => n.status === "signed")?.version ?? null,
          pending: list.find((n) => n.status === "pending")?.version ?? null,
        })
      )
      .catch(() => undefined); // older backend without agreements: no banner, no lock
  }, [id]);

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
    fetchOwnerNdas(id)
      .then(
        (list) =>
          !cancelled &&
          setNda({
            signed: list.find((n) => n.status === "signed")?.version ?? null,
            pending: list.find((n) => n.status === "pending")?.version ?? null,
          })
      )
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
      <div className="theme-sarthi min-h-dvh bg-ivory">
        <SarthiTopBar email={email} />
        <div className="mx-auto max-w-md p-6 text-sm">
        <p className="text-destructive">{error}</p>
        <Link href="/owner" className="mt-3 inline-block underline underline-offset-4">
          Back to your restaurants
        </Link>
        </div>
      </div>
    );
  }
  if (!menu) {
    return (
      <div className="theme-sarthi flex min-h-screen bg-ivory">
        <div className="hidden h-screen w-64 bg-charcoal lg:block" />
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
  const canView = isManager || hq; // HQ sees and changes everything an owner can; its changes are logged
  const accent = isHexColor(restaurant.accent_color) ? restaurant.accent_color : "#1c1c1e";
  const isPharmacy = restaurant.business_type === "pharmacy";
  // A pharmacy opens on its WhatsApp orders (the pharmacist's review queue); other stores never see that tab.
  const sections = SECTIONS.filter((s) => !s.pharmacy || isPharmacy);
  const current = sections.find((s) => s.key === section) ?? sections[0];
  const posName = pos ? (pos.provider === "petpooja" ? "Petpooja" : pos.provider) : null;
  const restricted = current.managers && !canView;

  const nav = (
    <nav aria-label="Console sections" className="flex flex-col gap-5">
      {GROUPS.map((group) => (
        <div key={group}>
          <p className="mb-1.5 px-2.5 text-[11px] font-bold tracking-[0.16em] text-white/40 uppercase">{group}</p>
          <ul className="flex flex-col gap-0.5">
            {sections.filter((s) => s.group === group).map((s) => {
              const Icon = s.icon;
              const active = s.key === current.key;
              return (
                <li key={s.key}>
                  <button
                    type="button"
                    onClick={() => setSection(s.key)}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none",
                      active ? "bg-white/10 font-semibold text-white" : "text-ink-soft hover:bg-white/5 hover:text-white"
                    )}
                  >
                    <Icon className={cn("size-4", active && "text-saffron")} aria-hidden />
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
    <div className="theme-sarthi flex min-h-screen bg-ivory">
      {/* Sidebar (desktop): the Sarthi AI brand on top, then the restaurant, then its sections. */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-charcoal text-white lg:flex">
        <div className="px-5 pt-5 pb-5">
          <Link href="/owner" aria-label="Your restaurants" className="inline-flex rounded-md focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
            <SarthiLogo variant="dark" />
          </Link>
        </div>
        <div className="mx-3 mb-3 flex items-center gap-3 rounded-[14px] bg-white/5 p-3 ring-1 ring-white/10">
          <RestaurantTile name={restaurant.name} color={accent} textColor={readableOn(accent)} className="size-10 text-lg" />
          <div className="min-w-0">
            <p className="truncate text-sm leading-tight font-semibold text-white">{restaurant.name}</p>
            <p className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-ink-soft">
              <span className={cn("size-1.5 rounded-full", restaurant.status === "live" ? "bg-saffron" : "bg-white/30")} />
              {restaurant.agent_name} · {restaurant.status === "live" ? "Live" : "Draft"}
            </p>
          </div>
        </div>
        <div className="px-3 pb-4">
          <Switcher current={restaurant} restaurants={restaurants} />
        </div>
        <div className="flex-1 overflow-y-auto px-3">{nav}</div>
        <div className="space-y-1 border-t border-white/10 p-3 text-sm">
          {OWNER_FEATURES.guestPageLink && (
            <Link
              href={guestPageUrl(restaurant.slug, { rootDomain: process.env.NEXT_PUBLIC_MERCHANT_DOMAIN })}
              target="_blank"
              className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-ink-soft hover:bg-white/5 hover:text-white"
            >
              <ExternalLink className="size-4" aria-hidden /> Guest page
            </Link>
          )}
          <Link
            href="/owner"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-ink-soft hover:bg-white/5 hover:text-white"
          >
            <LayoutDashboard className="size-4" aria-hidden /> All restaurants
          </Link>
          <button
            type="button"
            onClick={() => getSupabase().auth.signOut()}
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-ink-soft hover:bg-white/5 hover:text-white"
          >
            <LogOut className="size-4" aria-hidden /> Log out
          </button>
          <p className="truncate px-2.5 pt-1 text-[11px] text-white/40">{email}</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Phones and tablets: the Sarthi bar on top (the sidebar is hidden). */}
        <SarthiTopBar email={email} className="relative lg:hidden" />
        {hq && (
          <div className="flex items-center gap-2 bg-charcoal px-6 py-2 text-xs text-ivory lg:border-l lg:border-white/10">
            <ShieldCheck className="size-3.5 text-saffron" aria-hidden />
            <span>
              <span className="font-medium">Sarthi HQ</span> · full access. Every change you make is logged for {restaurant.name}.
            </span>
          </div>
        )}
        <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur">
          <div className="mx-auto flex w-full max-w-[1280px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <RestaurantTile name={restaurant.name} color={accent} textColor={readableOn(accent)} className="size-8 rounded-lg text-sm lg:hidden" />
              <div className="min-w-0">
                <p className="truncate text-xs text-muted-foreground lg:hidden">{restaurant.name}</p>
                <h1 className="truncate text-lg font-extrabold tracking-[-0.02em]">{current.label}</h1>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {!isPharmacy && <DeliveryToday restaurantId={restaurant.id} />}
              {/* Sarthi HQ looks in on many restaurants: their orders never ring or notify HQ. */}
              {!isPharmacy && !hq && <PhoneAlerts restaurantId={restaurant.id} />}
              {pos && <PosPill pos={pos} />}
            </div>
          </div>
        </header>

        {/* pb: room for the bottom navigation on phones and tablets */}
        <main className="mx-auto flex w-full max-w-[1280px] flex-col gap-5 p-4 pb-[calc(6.5rem+env(safe-area-inset-bottom))] sm:p-6 sm:pb-[calc(6.5rem+env(safe-area-inset-bottom))] lg:pb-6">
          {/* New orders and food-ready timers ring on every tab, for orders no POS handles. Not for Sarthi HQ. */}
          {!isPharmacy && !hq && <OrderAlarm restaurantId={restaurant.id} onOpenBoard={() => setSection("board")} />}
          {nda?.pending && current.key !== "agreement" && (
            <div className="flex flex-col gap-3 rounded-[14px] bg-charcoal px-5 py-4 text-white sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-3">
                <FileSignature className="mt-0.5 size-5 shrink-0 text-saffron" aria-hidden />
                <div>
                  <p className="text-[15px] font-semibold">
                    {nda.signed ? `Sarthi sent an updated agreement (v${nda.pending})` : "Your agreement with Sarthi is ready to sign"}
                  </p>
                  <p className="text-sm text-ink-soft">
                    {nda.signed
                      ? `Version ${nda.signed} stays in force until you sign the new one.`
                      : `${restaurant.agent_name} starts taking calls once it's signed.`}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSection("agreement")}
                className="h-10 shrink-0 cursor-pointer rounded-full bg-saffron px-4 text-sm font-semibold text-charcoal hover:bg-[#ffb43d]"
              >
                Review and sign
              </button>
            </div>
          )}
          {restricted ? (
            <p className="text-sm text-muted-foreground">Only owners and managers can see {current.label.toLowerCase()}.</p>
          ) : (
            <>
              {current.key === "pharmacy" && <PharmacyReviewTab restaurantId={restaurant.id} />}
              {current.key === "overview" && <OverviewTab restaurantId={restaurant.id} restaurantName={restaurant.name} />}
              {current.key === "menu" && (
                <div className="flex flex-col gap-4">
                  {/* A POS restaurant's menu follows the POS's own item timings. */}
                  {!posName && <ServingTimes restaurantId={restaurant.id} serving={menu.serving} onChanged={reload} />}
                  <MenuEditor menu={menu} onChanged={reload} posName={posName} />
                </div>
              )}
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
              {current.key === "settings" && (
                <SettingsTab
                  restaurant={restaurant}
                  onChanged={reload}
                  liveBlocked={nda && !nda.signed ? "You can go live once the agreement with Sarthi is signed (see Agreement)." : null}
                />
              )}
              {current.key === "agreement" && (
                <AgreementTab
                  restaurant={restaurant}
                  onSigned={() => {
                    loadNda();
                    void reload();
                  }}
                />
              )}
            </>
          )}
        </main>
      </div>
      <BottomNav
        sections={sections}
        current={current.key}
        onPick={setSection}
        primary={isPharmacy ? ["pharmacy", "callbacks", "overview", "menu"] : ["board", "callbacks", "overview", "menu"]}
        footer={
          <div className="flex flex-col gap-1 border-t pt-3 text-sm">
            {restaurants.length > 1 && (
              <Link href="/owner" className="flex items-center gap-3 rounded-lg px-2 py-2.5 hover:bg-muted">
                <LayoutDashboard className="size-4 text-muted-foreground" aria-hidden /> Switch restaurant
              </Link>
            )}
            {OWNER_FEATURES.guestPageLink && (
              <Link
                href={guestPageUrl(restaurant.slug, { rootDomain: process.env.NEXT_PUBLIC_MERCHANT_DOMAIN })}
                target="_blank"
                className="flex items-center gap-3 rounded-lg px-2 py-2.5 hover:bg-muted"
              >
                <ExternalLink className="size-4 text-muted-foreground" aria-hidden /> Guest page
              </Link>
            )}
            <button
              type="button"
              onClick={() => getSupabase().auth.signOut()}
              className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-2.5 text-left hover:bg-muted"
            >
              <LogOut className="size-4 text-muted-foreground" aria-hidden /> Log out
              <span className="ml-auto truncate text-xs text-muted-foreground">{email}</span>
            </button>
          </div>
        }
      />
    </div>
  );
}

/** Short names for the bottom bar, where five tabs share a phone's width. */
const SHORT_LABEL: Record<string, string> = { board: "Orders", callbacks: "Support", pharmacy: "Orders", menu: "Menu", overview: "Overview" };

/**
 * Phones and tablets: the four most used tabs in a bar at the bottom, in thumb reach, with Overview raised in the
 * middle, and every other tab under More. Desktop keeps the sidebar.
 */
function BottomNav({
  sections,
  current,
  onPick,
  primary,
  footer,
}: {
  sections: Section[];
  current: string;
  onPick: (key: string) => void;
  primary: string[];
  footer: ReactNode;
}) {
  const [moreOpen, setMoreOpen] = useState(false);
  const byKey = new Map(sections.map((s) => [s.key, s]));
  const [left1, left2, center, right1] = primary.map((k) => byKey.get(k)).filter((s): s is Section => Boolean(s));
  const rest = sections.filter((s) => !primary.includes(s.key));
  const inMore = rest.some((s) => s.key === current);

  const tab = (s: Section | undefined) => {
    if (!s) return <span />;
    const Icon = s.icon;
    const active = s.key === current;
    return (
      <button
        type="button"
        onClick={() => onPick(s.key)}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex min-h-14 cursor-pointer flex-col items-center justify-center gap-1 rounded-xl text-[11px] font-medium transition-colors focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none",
          active ? "text-saffron" : "text-white/60 active:text-white"
        )}
      >
        <Icon className="size-5" strokeWidth={active ? 2.4 : 2} aria-hidden />
        {SHORT_LABEL[s.key] ?? s.label}
      </button>
    );
  };

  const CenterIcon = center?.icon;
  const centerActive = center?.key === current;

  return (
    <>
      <nav
        aria-label="Console sections"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-charcoal pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        <div className="mx-auto grid h-16 max-w-xl grid-cols-5 items-center px-2">
          {tab(left1)}
          {tab(left2)}
          {center && CenterIcon ? (
            <button
              type="button"
              onClick={() => onPick(center.key)}
              aria-current={centerActive ? "page" : undefined}
              aria-label={center.label}
              className="flex cursor-pointer flex-col items-center gap-1 focus-visible:outline-none"
            >
              <span
                className={cn(
                  "-mt-7 flex size-14 items-center justify-center rounded-full shadow-lg ring-4 ring-charcoal transition-transform active:scale-95",
                  centerActive ? "bg-saffron text-charcoal" : "bg-white text-charcoal"
                )}
              >
                <CenterIcon className="size-6" strokeWidth={2.2} aria-hidden />
              </span>
              <span className={cn("text-[11px] font-medium", centerActive ? "text-saffron" : "text-white/60")}>
                {SHORT_LABEL[center.key] ?? center.label}
              </span>
            </button>
          ) : (
            <span />
          )}
          {tab(right1)}
          <button
            type="button"
            onClick={() => setMoreOpen(true)}
            aria-haspopup="dialog"
            aria-expanded={moreOpen}
            className={cn(
              "flex min-h-14 cursor-pointer flex-col items-center justify-center gap-1 rounded-xl text-[11px] font-medium focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none",
              inMore ? "text-saffron" : "text-white/60 active:text-white"
            )}
          >
            <MoreHorizontal className="size-5" strokeWidth={inMore ? 2.4 : 2} aria-hidden />
            More
          </button>
        </div>
      </nav>

      <Sheet open={moreOpen} onOpenChange={setMoreOpen}>
        <SheetContent side="bottom" className="theme-sarthi max-h-[85dvh] overflow-y-auto rounded-t-[20px] pb-[calc(1rem+env(safe-area-inset-bottom))]">
          <SheetHeader className="pb-0">
            <SheetTitle>More</SheetTitle>
            <SheetDescription className="sr-only">Every other section of your dashboard</SheetDescription>
          </SheetHeader>
          <div className="flex flex-col gap-4 px-4">
            {GROUPS.map((group) => {
              const items = rest.filter((s) => s.group === group);
              if (items.length === 0) return null;
              return (
                <div key={group}>
                  <p className="mb-2 text-[11px] font-bold tracking-[0.16em] text-muted-foreground uppercase">{group}</p>
                  <div className="grid grid-cols-3 gap-2">
                    {items.map((s) => {
                      const Icon = s.icon;
                      const active = s.key === current;
                      return (
                        <button
                          key={s.key}
                          type="button"
                          onClick={() => {
                            onPick(s.key);
                            setMoreOpen(false);
                          }}
                          className={cn(
                            "flex min-h-20 cursor-pointer flex-col items-center justify-center gap-1.5 rounded-xl border p-2 text-center text-xs font-medium transition-colors",
                            active ? "border-charcoal bg-charcoal text-white" : "bg-background hover:bg-muted"
                          )}
                        >
                          <Icon className={cn("size-5", active ? "text-saffron" : "text-muted-foreground")} aria-hidden />
                          {s.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
            {footer}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
