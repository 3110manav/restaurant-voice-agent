"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  AuthRequiredError,
  fetchAgentSettings,
  saveAgentSettings,
  type AgentSettings,
  type DiscountMode,
} from "@/lib/owner-api";

const EXAMPLE = `- Pasta comes in penne or spaghetti: always ask which, and put it in the dish's note.
- Every dish marked Jain-friendly can be made Jain: no onion, garlic or potato.
- Sizzlers take about 25 minutes. Say so when someone orders one.
- We deliver within 5 km of Andheri West. Further away, offer pickup.
- Last orders at 10:45 pm.`;

function when(iso: string | null): string | null {
  if (!iso) return null;
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function AgentSettingsTab({ restaurantId }: { restaurantId: string }) {
  const [settings, setSettings] = useState<AgentSettings | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    fetchAgentSettings(restaurantId)
      .then((next) => current && setSettings(next))
      .catch((err) => {
        if (current && !(err instanceof AuthRequiredError)) setError((err as Error).message);
      });
    return () => {
      current = false;
    };
  }, [restaurantId]);

  if (error) return <p className="text-sm text-destructive">{error}</p>;
  if (!settings) return <Skeleton className="h-64" />;
  return <AgentSettingsView restaurantId={restaurantId} settings={settings} onSaved={setSettings} />;
}

export function AgentSettingsView({
  restaurantId,
  settings,
  onSaved,
}: {
  restaurantId: string;
  settings: AgentSettings;
  onSaved: (s: AgentSettings) => void;
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
      <RuleBook restaurantId={restaurantId} settings={settings} onSaved={onSaved} />
      <WhatsAppNumbers restaurantId={restaurantId} settings={settings} onSaved={onSaved} />
    </div>
  );
}

function RuleBook({
  restaurantId,
  settings,
  onSaved,
}: {
  restaurantId: string;
  settings: AgentSettings;
  onSaved: (s: AgentSettings) => void;
}) {
  const [rules, setRules] = useState(settings.rules);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const changed = rules !== settings.rules;
  const tooLong = rules.length > settings.rules_limit;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const next = await saveAgentSettings(restaurantId, { rules });
      onSaved(next);
      setRules(next.rules);
      setMessage("Saved. Your agent follows it from the next call.");
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Rule book</CardTitle>
        <CardDescription>
          What your agent should know that isn&apos;t on the menu: special cases, timings, delivery limits, how you like
          things done. It reads this at the start of every call.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={save} className="flex flex-col gap-3">
          <Textarea
            aria-label="Rule book"
            value={rules}
            onChange={(e) => setRules(e.target.value)}
            placeholder={EXAMPLE}
            rows={12}
            className="font-mono text-sm leading-relaxed"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className={tooLong ? "font-medium text-destructive" : undefined}>
              {rules.length} / {settings.rules_limit} characters
            </span>
            {settings.rules_updated_at && <span>Last saved {when(settings.rules_updated_at)}</span>}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={saving || !changed || tooLong}>
              {saving ? "Saving…" : "Save rule book"}
            </Button>
            {!rules && (
              <Button type="button" variant="outline" onClick={() => setRules(EXAMPLE)}>
                Start from the example
              </Button>
            )}
            {message && <span className="text-sm text-muted-foreground">{message}</span>}
          </div>
          <p className="text-xs text-muted-foreground">
            Write one rule per line, as you would tell a new waiter. Prices, the bill and confirming the order are worked
            out by Sarthi from your menu, so a rule can&apos;t change them: edit the dish in the Menu tab instead.
          </p>
        </form>
      </CardContent>
    </Card>
  );
}

const label = "text-xs font-medium tracking-wide text-muted-foreground uppercase";

type Saving = "alert" | "team" | "upi" | "cod" | "updates" | "discount";

function WhatsAppNumbers({
  restaurantId,
  settings,
  onSaved,
}: {
  restaurantId: string;
  settings: AgentSettings;
  onSaved: (s: AgentSettings) => void;
}) {
  const { calls, whatsapp_sender: sender } = settings;
  const [alertNumber, setAlertNumber] = useState(calls?.alert_whatsapp ?? "");
  const [teamNumber, setTeamNumber] = useState(calls?.team_whatsapp ?? "");
  const [upiId, setUpiId] = useState(calls?.upi_id ?? "");
  const [payee, setPayee] = useState(calls?.upi_payee_name ?? "");
  const [saving, setSaving] = useState<Saving | null>(null);
  const [message, setMessage] = useState<{ on: Saving; text: string } | null>(null);
  const cod = calls?.cod_available !== false;
  const orderUpdates = calls?.order_updates_whatsapp === true;
  const discountMode: DiscountMode = calls?.discount_mode ?? "off";
  const [discountPct, setDiscountPct] = useState(String(calls?.discount_percent || 10));

  async function save(
    on: Saving,
    patch: {
      alert_whatsapp?: string;
      team_whatsapp?: string;
      upi_id?: string;
      upi_payee_name?: string;
      cod_available?: boolean;
      order_updates_whatsapp?: boolean;
      discount_mode?: DiscountMode;
      discount_percent?: number;
    }
  ) {
    setSaving(on);
    setMessage(null);
    try {
      const next = await saveAgentSettings(restaurantId, patch);
      onSaved(next);
      setAlertNumber(next.calls?.alert_whatsapp ?? alertNumber);
      setTeamNumber(next.calls?.team_whatsapp ?? "");
      setUpiId(next.calls?.upi_id ?? "");
      setPayee(next.calls?.upi_payee_name ?? "");
      setMessage({
        on,
        text:
          on === "discount"
            ? next.calls?.discount_mode === "always"
              ? `Saved. Every phone order now gets ${next.calls?.discount_percent}% off the food.`
              : next.calls?.discount_mode === "on_ask"
                ? `Saved. Guests who ask about an offer get ${next.calls?.discount_percent}% off the food.`
                : "Discount off."
          : on === "alert"
            ? "Saved. Alerts go to this number."
            : on === "team"
              ? next.calls?.team_whatsapp
                ? "Saved. Guests who ask for your team get this number."
                : "Removed. Guests who ask for your team get the order alerts number."
            : on === "updates"
              ? next.calls?.order_updates_whatsapp
                ? "On. New orders now come to this WhatsApp number too."
                : "Off. Orders stay on your dashboard; guests still get their bill on WhatsApp."
            : on === "cod"
              ? next.calls?.cod_available === false
                ? "Saved. Guests now pay by UPI first and reply DONE; you accept once the money is in."
                : "Saved. Guests can pay on delivery again."
              : next.calls?.upi_id
              ? "Saved. New bills show this UPI ID."
              : "UPI removed. Bills now say pay on delivery or at pickup.",
      });
    } catch (err) {
      setMessage({ on, text: (err as Error).message });
    } finally {
      setSaving(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Phone, WhatsApp & payment</CardTitle>
        <CardDescription>Where calls come in, where you hear about orders, and how guests pay.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5 text-sm">
        {!calls && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/5 p-3">
            <p className="font-medium">Start here: where should order alerts go?</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Save the WhatsApp number below first. That sets up phone ordering for this restaurant, and then you can add
              your UPI ID and choose how guests pay.
            </p>
          </div>
        )}
        {calls && (
          <div className="flex flex-col gap-1">
            <span className={label}>Calls answered on</span>
            {calls.calls_numbers?.length ? (
              <ul className="flex flex-col gap-0.5 font-medium">
                {calls.calls_numbers.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            ) : (
              <span className="font-medium">Not live yet: Sarthi will connect your number</span>
            )}
            <span className="text-xs text-muted-foreground">To add or change a number, contact Sarthi.</span>
            {calls.agent_name && <span className="text-xs text-muted-foreground">Your agent answers as {calls.agent_name}.</span>}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save("alert", { alert_whatsapp: alertNumber });
          }}
          className="flex flex-col gap-2"
        >
          <label htmlFor="alert-number" className={label}>
            Order alerts go to
          </label>
          <div className="flex gap-2">
            <Input
              id="alert-number"
              inputMode="tel"
              value={alertNumber}
              onChange={(e) => setAlertNumber(e.target.value)}
              placeholder="10-digit WhatsApp number"
            />
            <Button type="submit" disabled={saving !== null || !alertNumber.trim() || alertNumber === calls?.alert_whatsapp}>
              {saving === "alert" ? "Saving…" : "Save"}
            </Button>
          </div>
          <span className="text-xs text-muted-foreground">
            Callback requests and urgent problems (an order that didn&apos;t reach Petpooja, a bill that didn&apos;t reach
            the guest) arrive here on WhatsApp. Use any phone that has WhatsApp.
          </span>
          {message?.on === "alert" && <span className="text-xs">{message.text}</span>}
        </form>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save("team", { team_whatsapp: teamNumber });
          }}
          className="flex flex-col gap-2"
        >
          <label htmlFor="team-number" className={label}>
            Restaurant team&apos;s number (optional)
          </label>
          <div className="flex gap-2">
            <Input
              id="team-number"
              inputMode="tel"
              value={teamNumber}
              onChange={(e) => setTeamNumber(e.target.value)}
              placeholder="10-digit WhatsApp number"
              aria-describedby="team-number-hint"
              disabled={!calls}
            />
            <Button type="submit" disabled={!calls || saving !== null || teamNumber.trim() === (calls?.team_whatsapp ?? "")}>
              {saving === "team" ? "Saving…" : "Save"}
            </Button>
          </div>
          <span id="team-number-hint" className="text-xs text-muted-foreground">
            When a caller asks for your team, we send their reason here and give them this number on WhatsApp.
            {!calls?.team_whatsapp && " While this is empty, guests are given the order alerts number above."}
          </span>
          {message?.on === "team" && <span className="text-xs">{message.text}</span>}
        </form>
        <div className="flex flex-col gap-2">
          <div className="flex items-start justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <span id="order-updates-label" className={label}>
                Order updates on WhatsApp
              </span>
              <span id="order-updates-hint" className="text-xs text-muted-foreground">
                {orderUpdates
                  ? "On: every new order, a guest's \"I've paid\" and guest messages about an order also come to the number above, with Accept buttons."
                  : "Off: orders are on your dashboard (and in Petpooja, if connected), not on WhatsApp. Guests still get their bill and updates on WhatsApp."}
                {!orderUpdates && !cod && " With pay-first UPI on, switch this on so you can accept paid orders."}
              </span>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={orderUpdates}
              aria-labelledby="order-updates-label"
              aria-describedby="order-updates-hint"
              disabled={!calls || saving !== null}
              onClick={() => void save("updates", { order_updates_whatsapp: !orderUpdates })}
              className={`relative mt-0.5 inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
                orderUpdates ? "bg-emerald-600" : "bg-muted-foreground/30"
              }`}
            >
              <span
                className={`inline-block size-5 rounded-full bg-white shadow transition-transform ${orderUpdates ? "translate-x-5" : "translate-x-0.5"}`}
              />
            </button>
          </div>
          {message?.on === "updates" && <span className="text-xs">{message.text}</span>}
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void save("upi", { upi_id: upiId, upi_payee_name: payee });
          }}
          className="flex flex-col gap-2"
        >
          <label htmlFor="upi-id" className={label}>
            UPI for payments
          </label>
          <Input id="upi-id" value={upiId} onChange={(e) => setUpiId(e.target.value)} placeholder="yourname@okhdfcbank" disabled={!calls} />
          <Input
            aria-label="Payee name"
            value={payee}
            onChange={(e) => setPayee(e.target.value)}
            placeholder="Name on the UPI account"
            disabled={!calls}
          />
          <div className="flex items-center gap-2">
            <Button
              type="submit"
              variant="outline"
              disabled={!calls || saving !== null || (upiId === (calls?.upi_id ?? "") && payee === (calls?.upi_payee_name ?? ""))}
            >
              {saving === "upi" ? "Saving…" : "Save UPI"}
            </Button>
          </div>
          <span className="text-xs text-muted-foreground">
            {calls
              ? "The WhatsApp bill shows this UPI ID so guests can pay from any UPI app. Leave it empty to take payment on delivery or at pickup."
              : "Save the number for order alerts first."}
          </span>
          {message?.on === "upi" && <span className="text-xs">{message.text}</span>}
        </form>
        <div className="flex flex-col gap-2">
          <span className={label}>How guests pay</span>
          <div className="grid gap-2 sm:grid-cols-2">
            {(
              [
                [true, "Cash on delivery", "Guests pay when the food arrives (or at pickup). Your UPI ID is offered as an option."],
                [false, "Pay first by UPI", "The bill asks guests to pay by UPI and reply DONE. You check the payment, then accept the order."],
              ] as const
            ).map(([value, title, hint]) => (
              <button
                key={title}
                type="button"
                disabled={!calls || saving !== null || (!value && !calls?.upi_id)}
                aria-pressed={cod === value}
                onClick={() => cod !== value && void save("cod", { cod_available: value })}
                className={`rounded-xl border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                  cod === value ? "border-foreground bg-foreground/[0.04]" : "hover:bg-muted/60"
                }`}
              >
                <span className="font-medium">{title}</span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{hint}</span>
              </button>
            ))}
          </div>
          {calls && !calls.upi_id && (
            <span className="text-xs text-muted-foreground">Save a UPI ID above to let guests pay first.</span>
          )}
          {message?.on === "cod" && <span className="text-xs">{message.text}</span>}
        </div>
        <div className="flex flex-col gap-2">
          <span className={label}>Discount on phone orders</span>
          <div className="grid gap-2 sm:grid-cols-3">
            {(
              [
                ["off", "No discount", "Guests pay the menu price."],
                ["always", "Every phone order", "Arjun tells first-time guests it's for their first order, and regulars it's for them."],
                ["on_ask", "Only if the guest asks", "Given when a guest asks about an offer or discount."],
              ] as const
            ).map(([value, title, hint]) => (
              <button
                key={value}
                type="button"
                disabled={!calls || saving !== null}
                aria-pressed={discountMode === value}
                onClick={() => {
                  const pct = Number(discountPct);
                  if (discountMode === value) return;
                  void save("discount", value === "off" ? { discount_mode: "off" } : { discount_mode: value, discount_percent: pct });
                }}
                className={`rounded-xl border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                  discountMode === value ? "border-foreground bg-foreground/[0.04]" : "hover:bg-muted/60"
                }`}
              >
                <span className="font-medium">{title}</span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{hint}</span>
              </button>
            ))}
          </div>
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void save("discount", { discount_percent: Number(discountPct) });
            }}
          >
            <Input
              type="number"
              min={1}
              max={50}
              step={0.5}
              value={discountPct}
              onChange={(e) => setDiscountPct(e.target.value)}
              disabled={!calls || saving !== null}
              className="w-24"
              aria-label="Discount percentage"
            />
            <span className="text-muted-foreground">% off the food</span>
            {discountMode !== "off" && (
              <Button type="submit" size="sm" variant="outline" disabled={saving !== null}>
                {saving === "discount" ? "Saving…" : "Save %"}
              </Button>
            )}
          </form>
          <span className="text-xs text-muted-foreground">
            Worked out on the bill, so the total Arjun reads out, the WhatsApp bill and your POS all match.
          </span>
          {message?.on === "discount" && <span className="text-xs">{message.text}</span>}
        </div>
        <div className="flex flex-col gap-1">
          <span className={label}>Bills are sent from</span>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{sender.number ?? "Sarthi's WhatsApp number"}</span>
            <Badge variant={sender.own_number ? "default" : "secondary"}>
              {sender.own_number ? "Your business number" : "Shared Sarthi number"}
            </Badge>
          </div>
          <span className="text-xs text-muted-foreground">
            {sender.own_number
              ? "Guests see your restaurant's WhatsApp Business number. To change it, contact Sarthi."
              : "To send bills from your own WhatsApp Business number, share it with Sarthi and we'll connect it."}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}
