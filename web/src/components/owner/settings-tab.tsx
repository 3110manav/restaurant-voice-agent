"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { BrandSettings } from "@/components/owner/brand-settings";
import { syncEmbeddings, updateRestaurant, type OwnerRestaurant } from "@/lib/owner-api";

/** Draft or Live: whether guests can order. The owner's own switch, with a confirmation before going live. */
function StatusCard({
  restaurant,
  onChanged,
  readOnly,
  liveBlocked,
}: {
  restaurant: OwnerRestaurant;
  onChanged: () => Promise<void>;
  readOnly: boolean;
  /** Why Live can't be picked yet (the agreement isn't signed), or null. */
  liveBlocked?: string | null;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const live = restaurant.status === "live";

  async function setStatus(next: "draft" | "live") {
    if (next === restaurant.status) return;
    const question =
      next === "live"
        ? `Make ${restaurant.name} live? Guests can then order from it, and ${restaurant.agent_name} takes their calls.`
        : `Take ${restaurant.name} offline? Guests won't be able to order until you make it live again.`;
    if (!window.confirm(question)) return;
    setBusy(true);
    setMessage(null);
    try {
      await updateRestaurant(restaurant.id, { status: next });
      setMessage(next === "live" ? "You're live." : "Back to draft: hidden from guests.");
      await onChanged();
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const options = [
    { value: "draft" as const, title: "Draft", hint: "Hidden from guests. Nobody can order yet." },
    { value: "live" as const, title: "Live", hint: `Guests can order, and ${restaurant.agent_name} takes their calls.` },
  ];
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          Restaurant status
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ${
              live
                ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "bg-muted text-muted-foreground"
            }`}
          >
            <span className={`size-1.5 rounded-full ${live ? "bg-emerald-500" : "bg-muted-foreground/50"}`} />
            {live ? "Live" : "Draft"}
          </span>
        </CardTitle>
        <CardDescription>Whether guests can order from {restaurant.name}.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="grid gap-2 sm:grid-cols-2">
          {options.map((o) => (
            <button
              key={o.value}
              type="button"
              disabled={busy || readOnly || (o.value === "live" && !live && Boolean(liveBlocked))}
              onClick={() => setStatus(o.value)}
              aria-pressed={restaurant.status === o.value}
              className={`rounded-xl border px-4 py-3 text-left text-sm transition-colors disabled:cursor-not-allowed ${
                restaurant.status === o.value ? "border-foreground bg-foreground/[0.04]" : "hover:bg-muted/60"
              }`}
            >
              <span className="font-medium">{o.title}</span>
              <span className="mt-0.5 block text-xs text-muted-foreground">{o.hint}</span>
            </button>
          ))}
        </div>
        {readOnly && <p className="text-xs text-muted-foreground">Sarthi HQ view: read-only.</p>}
        {!live && liveBlocked && <p className="text-sm text-muted-foreground">{liveBlocked}</p>}
        {message && <p className="text-sm text-muted-foreground">{message}</p>}
      </CardContent>
    </Card>
  );
}

export function SettingsTab({
  restaurant,
  onChanged,
  readOnly = false,
  liveBlocked = null,
}: {
  restaurant: OwnerRestaurant;
  onChanged: () => Promise<void>;
  /** Sarthi HQ looking in. */
  readOnly?: boolean;
  /** Why the restaurant can't go live yet, or null. */
  liveBlocked?: string | null;
}) {
  const [form, setForm] = useState({
    name: restaurant.name,
    cuisine: restaurant.cuisine ?? "",
    tagline: restaurant.tagline ?? "",
    agent_name: restaurant.agent_name,
    accent_color: restaurant.accent_color ?? "#b45309",
  });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [syncMessage, setSyncMessage] = useState<string | null>(null);
  const set = (key: keyof typeof form, value: string) => setForm((f) => ({ ...f, [key]: value }));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      await updateRestaurant(restaurant.id, form);
      setMessage("Saved. New guest sessions use the updated details.");
      await onChanged();
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function resync() {
    setSyncMessage("Checking…");
    try {
      const r = await syncEmbeddings(restaurant.id);
      setSyncMessage(`Done — ${r.embedded} dish(es) re-indexed, ${r.unchanged} already up to date.`);
    } catch (err) {
      setSyncMessage((err as Error).message);
    }
  }

  const [switches, setSwitches] = useState({
    suggest_pairings: restaurant.suggest_pairings !== false,
    promote_bestsellers: restaurant.promote_bestsellers !== false,
    promote_new_items: restaurant.promote_new_items !== false,
  });
  const [switchMessage, setSwitchMessage] = useState<string | null>(null);

  async function flip(key: keyof typeof switches) {
    const next = { ...switches, [key]: !switches[key] };
    setSwitches(next); // shown at once; put back if the save fails
    setSwitchMessage("Saving…");
    try {
      await updateRestaurant(restaurant.id, { [key]: next[key] });
      setSwitchMessage("Saved. It applies to the next thing a guest says.");
      await onChanged();
    } catch (err) {
      setSwitches(switches);
      setSwitchMessage((err as Error).message);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <StatusCard restaurant={restaurant} onChanged={onChanged} readOnly={readOnly} liveBlocked={liveBlocked} />
      <BrandSettings restaurant={restaurant} onChanged={onChanged} />
      <Card>
        <CardHeader>
          <CardTitle>Restaurant details</CardTitle>
          <CardDescription>Shown to guests, and used by your waiter when it introduces itself.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={save} className="flex flex-col gap-3">
            <Input required placeholder="Name" value={form.name} onChange={(e) => set("name", e.target.value)} />
            <Input placeholder="Cuisine" value={form.cuisine} onChange={(e) => set("cuisine", e.target.value)} />
            <Input placeholder="Tagline" value={form.tagline} onChange={(e) => set("tagline", e.target.value)} />
            <Input
              required
              placeholder="Waiter's name"
              value={form.agent_name}
              onChange={(e) => set("agent_name", e.target.value)}
            />
            <label className="flex items-center gap-3 text-sm">
              Brand colour
              <input
                type="color"
                value={form.accent_color}
                onChange={(e) => set("accent_color", e.target.value)}
                className="h-8 w-12 rounded border"
              />
            </label>
            <div className="flex items-center gap-3">
              <Button type="submit" disabled={saving}>
                {saving ? "Saving…" : "Save changes"}
              </Button>
              {message && <span className="text-sm text-muted-foreground">{message}</span>}
            </div>
          </form>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Suggestions</CardTitle>
            <CardDescription>
              What {restaurant.agent_name} is allowed to suggest. Mark the dishes themselves on the Menu tab.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {(
              [
                ["suggest_pairings", "Suggest what goes with an order", "A side and a drink with the first order, a dessert at the end, picked from what each dish goes well with."],
                ["promote_bestsellers", "Recommend my bestsellers", "Lead with the dishes marked Bestseller when a guest asks what is good."],
                ["promote_new_items", "Promote new items", "Mention the dishes marked New, once, with a guest's first order."],
              ] as const
            ).map(([key, title, hint]) => (
              <label key={key} className="flex items-start gap-3 text-sm">
                <input type="checkbox" className="mt-1" checked={switches[key]} onChange={() => flip(key)} />
                <span>
                  {title}
                  <span className="block text-xs text-muted-foreground">{hint}</span>
                </span>
              </label>
            ))}
            {switchMessage && <span className="text-sm text-muted-foreground">{switchMessage}</span>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Search index</CardTitle>
            <CardDescription>
              Every save keeps {restaurant.agent_name}&apos;s search up to date automatically. If a save ever reported that
              search would catch up later, this brings it in line — it only re-indexes dishes that changed.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center gap-3">
            <Button size="sm" variant="outline" onClick={resync}>
              Re-sync search index
            </Button>
            {syncMessage && <span className="text-sm text-muted-foreground">{syncMessage}</span>}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
