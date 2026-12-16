"use client";

import { ArrowUp, Plus, X } from "lucide-react";
import { useMemo, useState } from "react";

import { Input } from "@/components/ui/input";
import type { MenuItem, OrderRole } from "@/lib/api";

export const MAX_PAIRS = 10;

export const ROLE_LABELS: Record<OrderRole, string> = {
  food: "Main dish",
  side: "Side",
  drink: "Drink",
  dessert: "Dessert",
};

// The same rules as the waiter's (app/agent/salesflow.py role_of): the owner's role first, else the menu section.
const DRINK = /\b(drink|beverage|juice|shake|lassi|coffee|tea|mocktail|soda|cooler|cocktail|wine|beer|breezer)s?\b/i;
const DESSERT = /\b(dessert|sweet)s?\b/i;
const SIDE = /\b(bread|side|raita|rice|salad)s?\b/i;

export function roleOf(dish: Pick<MenuItem, "order_role" | "category">): OrderRole {
  if (dish.order_role) return dish.order_role;
  const category = dish.category ?? "";
  if (DESSERT.test(category)) return "dessert";
  if (DRINK.test(category)) return "drink";
  if (SIDE.test(category)) return "side";
  return "food";
}

/** The owner's "goes well with" list for one dish: picked from the menu's own dishes, best first. */
export function DishPairings({
  agentName,
  dishId,
  dishName,
  dishRole,
  menu,
  value,
  onChange,
}: {
  agentName: string;
  dishId: string | null;
  dishName: string;
  dishRole: OrderRole;
  menu: MenuItem[];
  value: string[];
  onChange: (pairs: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const byName = useMemo(() => new Map(menu.map((d) => [d.name.toLowerCase(), d])), [menu]);
  const chosen = new Set(value.map((v) => v.toLowerCase()));
  const full = value.length >= MAX_PAIRS;

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return menu
      .filter(
        (d) =>
          d.id !== dishId &&
          d.name.toLowerCase() !== dishName.trim().toLowerCase() &&
          !chosen.has(d.name.toLowerCase()) &&
          (d.name.toLowerCase().includes(q) || d.category.toLowerCase().includes(q))
      )
      .slice(0, 8);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, menu, dishId, dishName, value]);

  const add = (name: string) => {
    if (full) return;
    onChange([...value, name]);
    setQuery("");
  };
  const move = (i: number) => onChange(value.map((v, j) => (j === i - 1 ? value[i] : j === i ? value[i - 1] : v)));

  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted-foreground">
        {dishRole === "food"
          ? `When a guest orders this, ${agentName} offers a side and a drink from this list first, then a dessert before reading the order back. Higher up is tried first. Main dishes here aren't offered, but help ${agentName} answer "what goes well with this?".`
          : `${agentName} offers sides, drinks and desserts from the lists of main dishes. On this dish, the list helps ${agentName} answer "what goes well with this?".`}{" "}
        A non-veg pairing is skipped for an all-veg order, and an unavailable one is never offered.
      </p>

      {value.length > 0 && (
        <ol className="flex flex-col gap-1">
          {value.map((name, i) => {
            const dish = byName.get(name.toLowerCase());
            return (
              <li key={name} className="flex items-center gap-2 rounded-lg border px-2 py-1 text-sm">
                <span className="w-4 text-xs text-muted-foreground">{i + 1}</span>
                <span className="min-w-0 flex-1 truncate">{name}</span>
                {dish ? (
                  <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                    {ROLE_LABELS[roleOf(dish)]}
                    {dish.is_available === false ? " · off" : ""}
                  </span>
                ) : (
                  <span className="shrink-0 rounded-full bg-destructive/10 px-2 py-0.5 text-[11px] text-destructive">
                    not on the menu
                  </span>
                )}
                <button
                  type="button"
                  className="rounded p-1 text-muted-foreground hover:bg-muted disabled:opacity-30"
                  aria-label={`Move ${name} up`}
                  disabled={i === 0}
                  onClick={() => move(i)}
                >
                  <ArrowUp className="size-3.5" />
                </button>
                <button
                  type="button"
                  className="rounded p-1 text-muted-foreground hover:bg-muted"
                  aria-label={`Remove ${name}`}
                  onClick={() => onChange(value.filter((_, j) => j !== i))}
                >
                  <X className="size-3.5" />
                </button>
              </li>
            );
          })}
        </ol>
      )}

      <Input
        placeholder={full ? `At most ${MAX_PAIRS} dishes` : "Search your menu to add a dish…"}
        disabled={full}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault(); // Enter picks the first match instead of saving the dish
            if (matches[0]) add(matches[0].name);
          }
        }}
      />
      {matches.length > 0 && (
        <ul className="flex flex-col overflow-hidden rounded-lg border">
          {matches.map((d) => (
            <li key={d.id}>
              <button
                type="button"
                className="flex w-full items-center gap-2 px-2 py-1.5 text-left text-sm hover:bg-muted"
                onClick={() => add(d.name)}
              >
                <Plus className="size-3.5 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate">{d.name}</span>
                <span className="shrink-0 text-[11px] text-muted-foreground">
                  {ROLE_LABELS[roleOf(d)]} · {d.category}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {query.trim() && matches.length === 0 && (
        <p className="text-xs text-muted-foreground">No other dish on your menu matches “{query.trim()}”.</p>
      )}
    </div>
  );
}
