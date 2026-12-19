"use client";

import { useCallback, useState } from "react";

import { usePolled } from "@/components/owner/pilot-tabs";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { fetchMenuTimings, saveCategoryTimes, type CategoryTimes, type ServeWindow } from "@/lib/owner-api";
import { cn } from "@/lib/utils";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function summary(windows: ServeWindow[]): string {
  if (!windows.length) return "All day";
  return windows
    .map((w) => `${w.from}–${w.to}${w.days?.length ? ` (${w.days.map((d) => DAYS[d]).join(", ")})` : ""}`)
    .join(", ");
}

/** The Menu tab's "Serving times": breakfast only in the morning, lunch from noon, checked on every call. */
export function ServingTimes({
  restaurantId,
  serving,
  onChanged,
}: {
  restaurantId: string;
  /** From the menu: whether each timed category is served at this moment. */
  serving?: Record<string, { times: string; now: boolean }>;
  onChanged?: () => Promise<void>;
}) {
  const load = useCallback(() => fetchMenuTimings(restaurantId), [restaurantId]);
  const { data, error, refresh } = usePolled<CategoryTimes[]>(load, 0);
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const timed = (data ?? []).filter((c) => c.serve_times.length).length;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle className="text-base">Serving times</CardTitle>
          <CardDescription>
            Sell a category only at certain hours, like breakfast 7:00–11:30. Outside them the agent tells the guest
            when it is served. {data ? `${timed} of ${data.length} categories have times; the rest are all day.` : ""}
          </CardDescription>
        </div>
        <Button size="sm" variant="outline" className="h-9 shrink-0" onClick={() => setOpen((o) => !o)}>
          {open ? "Hide" : "Set times"}
        </Button>
      </CardHeader>
      {open && (
        <CardContent className="flex flex-col">
          {error && <p className="text-sm text-destructive">{error}</p>}
          {!data ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : data.length === 0 ? (
            <p className="text-sm text-muted-foreground">No categories yet.</p>
          ) : (
            data.map((c) =>
              editing === c.id ? (
                <CategoryEditor
                  key={c.id}
                  restaurantId={restaurantId}
                  category={c}
                  onDone={() => {
                    setEditing(null);
                    refresh();
                    void onChanged?.(); // the menu list's badges
                  }}
                />
              ) : (
                <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 border-t py-2.5 text-sm first:border-t-0">
                  <span className="font-medium">{c.name}</span>
                  <span className="flex items-center gap-3">
                    <span className={cn(c.serve_times.length ? "" : "text-muted-foreground")}>{summary(c.serve_times)}</span>
                    {c.serve_times.length > 0 && serving?.[c.name] && (
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.5 text-[11px] font-medium",
                          serving[c.name].now
                            ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                            : "bg-amber-500/15 text-amber-800 dark:text-amber-300"
                        )}
                      >
                        {serving[c.name].now ? "Serving now" : "Not served now"}
                      </span>
                    )}
                    <Button size="sm" variant="ghost" className="h-8" onClick={() => setEditing(c.id)}>
                      Edit
                    </Button>
                  </span>
                </div>
              )
            )
          )}
        </CardContent>
      )}
    </Card>
  );
}

function CategoryEditor({ restaurantId, category, onDone }: { restaurantId: string; category: CategoryTimes; onDone: () => void }) {
  const [windows, setWindows] = useState<ServeWindow[]>(category.serve_times.map((w) => ({ ...w, days: w.days ?? [] })));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const update = (i: number, patch: Partial<ServeWindow>) =>
    setWindows((ws) => ws.map((w, j) => (j === i ? { ...w, ...patch } : w)));
  const toggleDay = (i: number, day: number) => {
    const days = windows[i].days ?? [];
    update(i, { days: days.includes(day) ? days.filter((d) => d !== day) : [...days, day].sort() });
  };

  async function save(next: ServeWindow[]) {
    setSaving(true);
    setError(null);
    try {
      await saveCategoryTimes(restaurantId, category.id, next.map((w) => (w.days?.length ? w : { from: w.from, to: w.to })));
      onDone();
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-md border bg-muted/30 p-3 text-sm">
      <span className="font-medium">{category.name}</span>
      {windows.length === 0 && <span className="text-muted-foreground">Served all day. Add a time window to limit it.</span>}
      {windows.map((w, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <Input type="time" aria-label="From" value={w.from} onChange={(e) => update(i, { from: e.target.value })} className="h-9 w-32" />
          <span>to</span>
          <Input type="time" aria-label="To" value={w.to} onChange={(e) => update(i, { to: e.target.value })} className="h-9 w-32" />
          <span className="flex flex-wrap gap-1">
            {DAYS.map((d, day) => (
              <button
                key={d}
                type="button"
                onClick={() => toggleDay(i, day)}
                className={cn(
                  "h-8 rounded-md border px-2 text-xs",
                  w.days?.includes(day) ? "border-foreground bg-foreground text-background" : "text-muted-foreground"
                )}
              >
                {d}
              </button>
            ))}
          </span>
          <Button size="sm" variant="ghost" className="h-8" onClick={() => setWindows((ws) => ws.filter((_, j) => j !== i))}>
            Remove
          </Button>
        </div>
      ))}
      <p className="text-xs text-muted-foreground">No day picked means every day. A window can run past midnight (22:00 to 02:00).</p>
      {error && <p className="text-destructive">{error}</p>}
      <div className="flex flex-wrap gap-2">
        {windows.length < 4 && (
          <Button size="sm" variant="outline" className="h-9" onClick={() => setWindows((ws) => [...ws, { from: "07:00", to: "11:30", days: [] }])}>
            Add time window
          </Button>
        )}
        <Button size="sm" className="h-9" disabled={saving} onClick={() => save(windows)}>
          {saving ? "Saving…" : "Save"}
        </Button>
        {category.serve_times.length > 0 && (
          <Button size="sm" variant="ghost" className="h-9" disabled={saving} onClick={() => save([])}>
            Make all day
          </Button>
        )}
        <Button size="sm" variant="ghost" className="h-9" disabled={saving} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
