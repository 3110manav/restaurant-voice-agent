"use client";

import { Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { DishSheet } from "@/components/owner/dish-sheet";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { MenuItem } from "@/lib/api";
import { deleteDish, saveDish, type OwnerMenu } from "@/lib/owner-api";
import { cn, formatPrice } from "@/lib/utils";

function priceLabel(dish: MenuItem): string {
  if (dish.variants?.length) return dish.variants.map((v) => `${v.name} ${formatPrice(v.price)}`).join(" · ");
  return formatPrice(dish.price);
}

const STORY_BADGE: Record<string, string> = { approved: "Story ✓", ai_draft: "Story: draft", missing: "No story" };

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
  const [editing, setEditing] = useState<MenuItem | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [sheetKey, setSheetKey] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [busySection, setBusySection] = useState<string | null>(null);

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

  async function toggleAvailable(dish: MenuItem) {
    setError(null);
    try {
      await saveDish(restaurant.id, dish.id, { is_available: dish.is_available === false });
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  /** A POS dish's "Available" switch: Petpooja sends the whole offline menu, and the owner switches off what isn't
   * sold on calls (sizzlers, dine-in platters). Stock still comes from the POS. */
  async function toggleOnCalls(dish: MenuItem) {
    setError(null);
    try {
      await saveDish(restaurant.id, dish.id, { sold_on_calls: dish.sold_on_calls === false });
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  /** Every POS dish of one section on or off for calls at once ("Sizzlers" off). */
  async function setSectionOnCalls(category: string, items: MenuItem[], on: boolean) {
    const change = items.filter((d) => d.pos_item_id && (d.sold_on_calls !== false) !== on);
    if (!change.length) return;
    setError(null);
    setBusySection(category);
    try {
      for (const dish of change) await saveDish(restaurant.id, dish.id, { sold_on_calls: on });
      setNotice(`${change.length} ${category} ${change.length === 1 ? "dish is" : "dishes are"} now ${on ? "available" : "unavailable"} on calls.`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusySection(null);
      await onChanged();
    }
  }

  /** Marks or unmarks a dish for the waiter to push (see the "Suggestions" switches in Settings). */
  async function toggleFlag(dish: MenuItem, flag: "is_bestseller" | "is_new") {
    setError(null);
    try {
      await saveDish(restaurant.id, dish.id, { [flag]: !dish[flag] });
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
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
            <h3 className="text-sm font-semibold text-muted-foreground">
              {category} ({items.length})
            </h3>
            {!readOnly && items.some((d) => d.pos_item_id) && (
              <div className="flex items-center gap-1 text-xs">
                <span className="text-muted-foreground">On calls:</span>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={busySection !== null || items.every((d) => !d.pos_item_id || d.sold_on_calls !== false)}
                  onClick={() => setSectionOnCalls(category, items, true)}
                >
                  All available
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={busySection !== null || items.every((d) => !d.pos_item_id || d.sold_on_calls === false)}
                  onClick={() => setSectionOnCalls(category, items, false)}
                >
                  {busySection === category ? "Saving…" : "All unavailable"}
                </Button>
              </div>
            )}
          </div>
          <div className="divide-y rounded-lg border">
            {items.map((dish) => (
              <div
                key={dish.id}
                className={cn("flex flex-wrap items-center gap-3 px-3 py-2", dish.is_available === false && "opacity-60")}
              >
                <span
                  className={cn("size-2.5 shrink-0 rounded-full", dish.veg ? "bg-emerald-600" : "bg-red-600")}
                  aria-label={dish.veg ? "Vegetarian" : "Non-vegetarian"}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{dish.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{priceLabel(dish)}</p>
                </div>
                <Badge variant="outline" className="text-[10px]">
                  {STORY_BADGE[dish.knowledge_status ?? "missing"]}
                </Badge>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={Boolean(dish.is_bestseller)}
                    onChange={() => toggleFlag(dish, "is_bestseller")}
                    aria-label={`${dish.name} bestseller`}
                  />
                  Bestseller
                </label>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={Boolean(dish.is_new)}
                    onChange={() => toggleFlag(dish, "is_new")}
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
                        disabled={readOnly || busySection !== null}
                        checked={dish.sold_on_calls !== false}
                        onChange={() => toggleOnCalls(dish)}
                        aria-label={`${dish.name} available on calls`}
                      />
                      Available
                    </label>
                  </>
                ) : (
                  <label className="flex items-center gap-1.5 text-xs">
                    <input
                      type="checkbox"
                      disabled={readOnly}
                      checked={dish.is_available !== false}
                      onChange={() => toggleAvailable(dish)}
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

      <DishSheet
        key={sheetKey}
        open={sheetOpen}
        onOpenChange={setSheetOpen}
        restaurant={restaurant}
        dish={editing}
        categories={categories}
        onSaved={(message) => {
          setNotice(message);
          void onChanged();
        }}
      />
    </div>
  );
}
