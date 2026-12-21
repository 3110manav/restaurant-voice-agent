"use client";

import { Pencil, Plus, RefreshCw, Trash2, Undo2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { useUrlState } from "@/hooks/use-url-state";

import { DishSheet } from "@/components/owner/dish-sheet";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { MenuItem } from "@/lib/api";
import { deleteDish, saveDishFlags, type DishFlags, type OwnerMenu } from "@/lib/owner-api";
import { cn, formatPrice } from "@/lib/utils";

function priceLabel(dish: MenuItem): string {
  if (dish.variants?.length) return dish.variants.map((v) => `${v.name} ${formatPrice(v.price)}`).join(" · ");
  return formatPrice(dish.price);
}

const STORY_BADGE: Record<string, string> = { approved: "Story ✓", ai_draft: "Story: draft", missing: "No story" };

type Flag = keyof DishFlags;

/** A switch as saved: "Available" is sold_on_calls for a POS dish (its stock is the POS's), is_available otherwise. */
function saved(dish: MenuItem, flag: Flag): boolean {
  if (flag === "is_bestseller") return Boolean(dish.is_bestseller);
  if (flag === "is_new") return Boolean(dish.is_new);
  if (flag === "sold_on_calls") return dish.sold_on_calls !== false;
  return dish.is_available !== false;
}

const availableFlag = (dish: MenuItem): Flag => (dish.pos_item_id ? "sold_on_calls" : "is_available");

export function MenuEditor({
  menu,
  onChanged,
  readOnly = false,
  posName = null,
}: {
  menu: OwnerMenu;
  onChanged: () => Promise<void>;
  /** Sarthi HQ looking in: everything visible, nothing changeable. */
  readOnly?: boolean;
  /** The POS the menu comes from ("Petpooja"): its dishes' names, prices, sizes and stock are changed there. */
  posName?: string | null;
}) {
  const { restaurant, categories, dishes } = menu;
  const serving = menu.serving ?? {};
  const [editing, setEditing] = useState<MenuItem | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [sheetKey, setSheetKey] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useUrlState<string>("menu_search", "");
  // Ticks not saved yet, per dish: one Save sends them all in one request (saveDishFlags).
  const [pending, setPending] = useState<Record<string, DishFlags>>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(null), 5000);
    return () => clearTimeout(t);
  }, [notice]);

  const grouped = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const visible = q ? dishes.filter((d) => d.name.toLowerCase().includes(q)) : dishes;
    return categories
      .map((c) => ({ category: c, items: visible.filter((d) => d.category === c) }))
      .filter((g) => g.items.length > 0);
  }, [categories, dishes, filter]);

  // Only ticks that still differ from the saved menu (the page refreshes every 15 seconds, so one may have landed).
  const changes = useMemo(() => {
    const byId = new Map(dishes.map((d) => [d.id, d]));
    return Object.entries(pending).flatMap(([id, flags]) => {
      const dish = byId.get(id);
      if (!dish) return [];
      const diff = Object.fromEntries(
        (Object.entries(flags) as [Flag, boolean][]).filter(([flag, value]) => value !== saved(dish, flag))
      ) as DishFlags;
      return Object.keys(diff).length ? [{ id, ...diff }] : [];
    });
  }, [dishes, pending]);
  const dirty = new Set(changes.map((c) => c.id));

  // Leaving the page with unsaved ticks asks first.
  useEffect(() => {
    if (!changes.length) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changes.length]);

  const value = (dish: MenuItem, flag: Flag) => pending[dish.id]?.[flag] ?? saved(dish, flag);

  function tick(items: MenuItem[], flag: Flag | ((d: MenuItem) => Flag), to: boolean | null) {
    setNotice(null);
    setPending((p) => {
      const next = { ...p };
      for (const dish of items) {
        const key = typeof flag === "function" ? flag(dish) : flag;
        const target = to ?? !(p[dish.id]?.[key] ?? saved(dish, key)); // from the latest ticks, not this render's
        const flags = { ...next[dish.id] };
        if (target === saved(dish, key)) delete flags[key];
        else flags[key] = target;
        if (Object.keys(flags).length) next[dish.id] = flags;
        else delete next[dish.id];
      }
      return next;
    });
  }

  async function saveAll() {
    if (!changes.length) return;
    setError(null);
    setSaving(true);
    try {
      const { updated } = await saveDishFlags(restaurant.id, changes);
      setPending({});
      setNotice(`Saved ${updated} ${updated === 1 ? "dish" : "dishes"}. ${restaurant.agent_name} uses the changes right away.`);
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  const withStory = dishes.filter((d) => d.long_description).length;
  const unavailable = dishes.filter((d) => d.is_available === false).length;
  const offCalls = dishes.filter((d) => d.pos_item_id && d.sold_on_calls === false).length;
  const bestsellers = dishes.filter((d) => d.is_bestseller).length;
  const fresh = dishes.filter((d) => d.is_new).length;

  function openSheet(dish: MenuItem | null) {
    setEditing(dish);
    setSheetKey((k) => k + 1); // fresh form per dish
    setSheetOpen(true);
  }

  async function remove(dish: MenuItem) {
    if (!window.confirm(`Delete "${dish.name}" from the menu?`)) return;
    setError(null);
    try {
      await deleteDish(restaurant.id, dish.id);
      setNotice(`Deleted "${dish.name}".`);
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const fromPos = dishes.filter((d) => d.pos_item_id).length;

  return (
    <div className="flex flex-col gap-4">
      {posName && fromPos > 0 && (
        <div className="flex items-start gap-3 rounded-xl border border-sky-500/30 bg-sky-500/5 p-3 text-sm">
          <RefreshCw className="mt-0.5 size-4 shrink-0 text-sky-600 dark:text-sky-400" aria-hidden />
          <p>
            <span className="font-medium">{fromPos} dishes come from {posName}.</span>{" "}
            <span className="text-muted-foreground">
              Their names, prices, sizes and stock update by themselves when you change them in {posName} (this page
              refreshes every 15 seconds). {posName} sends your whole offline menu, so switch off{" "}
              <span className="font-medium text-foreground">Available</span> for anything you don&apos;t sell on phone
              orders (sizzlers, dine-in platters): the agent won&apos;t offer it, and tells callers it isn&apos;t available.
              Here you also choose what the waiter recommends (bestseller, new, promo note) and how each dish is described.
            </span>
          </p>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {dishes.length} dishes · {withStory} with a story · {unavailable} unavailable
          {offCalls > 0 && ` (${offCalls} switched off for calls)`} · {bestsellers} bestsellers · {fresh} new
        </p>
        <div className="flex gap-2">
          <input
            placeholder="Search dishes…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="h-8 w-44 rounded-lg border border-input bg-transparent px-2.5 text-sm"
          />
          {!readOnly && !(posName && fromPos > 0) && (
            <Button size="sm" onClick={() => openSheet(null)}>
              <Plus className="size-3.5" /> Add dish
            </Button>
          )}
        </div>
      </div>

      {notice && <p className="rounded-lg border bg-muted/50 px-3 py-2 text-sm">{notice}</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}

      {grouped.map(({ category, items }) => (
        <section key={category} className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-muted-foreground">
              {category} ({items.length})
              {serving[category] && <ServingBadge {...serving[category]} />}
            </h3>
            {!readOnly && items.some((d) => d.pos_item_id) && (
              <div className="flex items-center gap-1 text-xs">
                <span className="text-muted-foreground">On calls:</span>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={saving || items.every((d) => !d.pos_item_id || value(d, "sold_on_calls"))}
                  onClick={() => tick(items.filter((d) => d.pos_item_id), "sold_on_calls", true)}
                >
                  All available
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={saving || items.every((d) => !d.pos_item_id || !value(d, "sold_on_calls"))}
                  onClick={() => tick(items.filter((d) => d.pos_item_id), "sold_on_calls", false)}
                >
                  All unavailable
                </Button>
              </div>
            )}
          </div>
          <div className="divide-y rounded-lg border">
            {items.map((dish) => (
              <div
                key={dish.id}
                className={cn(
                  "flex flex-wrap items-center gap-3 border-l-2 border-l-transparent px-3 py-2",
                  !value(dish, availableFlag(dish)) && "opacity-60",
                  dirty.has(dish.id) && "border-l-amber-500 bg-amber-500/5"
                )}
              >
                <span
                  className={cn("size-2.5 shrink-0 rounded-full", dish.veg ? "bg-emerald-600" : "bg-red-600")}
                  aria-label={dish.veg ? "Vegetarian" : "Non-vegetarian"}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{dish.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{priceLabel(dish)}</p>
                </div>
                {serving[dish.category]?.now === false && <ServingBadge {...serving[dish.category]} />}
                <Badge variant="outline" className="text-[10px]">
                  {STORY_BADGE[dish.knowledge_status ?? "missing"]}
                </Badge>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    disabled={readOnly || saving}
                    checked={value(dish, "is_bestseller")}
                    onChange={() => tick([dish], "is_bestseller", null)}
                    aria-label={`${dish.name} bestseller`}
                  />
                  Bestseller
                </label>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    disabled={readOnly || saving}
                    checked={value(dish, "is_new")}
                    onChange={() => tick([dish], "is_new", null)}
                    aria-label={`${dish.name} new`}
                  />
                  New
                </label>
                {dish.pos_item_id ? (
                  <>
                    {(dish.in_stock ?? dish.is_available) === false && (
                      <span
                        className="inline-flex items-center gap-1 rounded-full bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-700 dark:text-rose-300"
                        title={`Stock comes from ${posName ?? "your POS"}: switch it back on there`}
                      >
                        <span className="size-1.5 rounded-full bg-rose-500" />
                        Out of stock in {posName ?? "POS"}
                      </span>
                    )}
                    <label
                      className="flex items-center gap-1.5 text-xs"
                      title="Switch off what you don't sell on phone orders: the agent won't offer it, and tells callers it isn't available"
                    >
                      <input
                        type="checkbox"
                        disabled={readOnly || saving}
                        checked={value(dish, "sold_on_calls")}
                        onChange={() => tick([dish], "sold_on_calls", null)}
                        aria-label={`${dish.name} available on calls`}
                      />
                      Available
                    </label>
                  </>
                ) : (
                  <label className="flex items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      disabled={readOnly || saving}
                      checked={value(dish, "is_available")}
                      onChange={() => tick([dish], "is_available", null)}
                      aria-label={`${dish.name} available`}
                    />
                    Available
                  </label>
                )}
                {!readOnly && (
                  <Button size="icon" variant="ghost" onClick={() => openSheet(dish)} aria-label={`Edit ${dish.name}`}>
                    <Pencil className="size-4" />
                  </Button>
                )}
                {!readOnly && !dish.pos_item_id && (
                  <Button size="icon" variant="ghost" onClick={() => remove(dish)} aria-label={`Delete ${dish.name}`}>
                    <Trash2 className="size-4" />
                  </Button>
                )}
              </div>
            ))}
          </div>
        </section>
      ))}
      {grouped.length === 0 && <p className="text-sm text-muted-foreground">No dishes match.</p>}

      {!readOnly && changes.length > 0 && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-background/95 px-4 py-3 shadow-lg backdrop-blur">
          <p className="text-sm">
            <span className="font-medium">
              {changes.length} {changes.length === 1 ? "dish" : "dishes"} changed
            </span>{" "}
            <span className="text-muted-foreground">· not saved yet</span>
          </p>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" disabled={saving} onClick={() => setPending({})}>
              <Undo2 className="size-3.5" /> Discard
            </Button>
            <Button size="sm" disabled={saving} onClick={saveAll}>
              {saving ? "Saving…" : "Save changes"}
            </Button>
          </div>
        </div>
      )}

      <DishSheet
        key={sheetKey}
        open={sheetOpen}
        onOpenChange={setSheetOpen}
        restaurant={restaurant}
        dish={editing}
        categories={categories}
        menu={dishes}
        onSaved={(message) => {
          setNotice(message);
          void onChanged();
        }}
      />
    </div>
  );
}

/** A timed category (breakfast 7-11:30): green while it is served, amber outside its times, when calls can't sell it. */
function ServingBadge({ times, now }: { times: string; now: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium",
        now ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" : "bg-amber-500/15 text-amber-800 dark:text-amber-300"
      )}
      title={now ? `Served ${times}` : `Callers can't order this now: served ${times}`}
    >
      <span className={cn("size-1.5 rounded-full", now ? "bg-emerald-500" : "bg-amber-500")} />
      {now ? `Serving now · ${times}` : `Not served now · ${times}`}
    </span>
  );
}
