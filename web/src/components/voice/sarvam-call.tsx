"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Clock, Phone, PhoneOff, ShoppingBag, Wrench } from "lucide-react";
import { AgentState, BrowserAudioInterface, ConversationAgent, InteractionType } from "sarvam-conv-ai-sdk/browser";

import { Button } from "@/components/ui/button";
import { AgentOrb, type OrbState } from "@/components/voice/agent-orb";

/**
 * A browser call to the restaurant agent running on Sarvam Samvaad. Sarvam hears, thinks and speaks; the menu,
 * cart and order live in our backend, which Samvaad calls through its API tools (app/samvaad). The page names
 * the restaurant in the `store_slug` agent variable, so one Samvaad agent serves every restaurant.
 *
 * The SDK's signed-URL request goes to /api/sarvam/... (our proxy adds the Sarvam key server-side), and the
 * live cart is read from /api/sarvam/cart/{interaction id} while the call is going.
 */

interface Store {
  slug: string;
  name: string;
  agent_name?: string | null;
}

interface SarvamConfig {
  enabled: boolean;
  org_id: string;
  workspace_id: string;
  app_id: string;
  version: string | null;
  stores: Store[];
}

interface CartLine {
  id: string;
  name: string;
  price: number;
  quantity: number;
  variant?: string;
}

interface ToolCall {
  tool: string;
  args: Record<string, string>;
  result: string;
  ms: number;
  failed: boolean;
  at: number; // unix seconds, from the backend
}

// The agent version Sarvam connected the call to, read by the backend from Sarvam's own signed URL.
interface CallVersion {
  version: number;
  reference_id: string;
  asked_version: number | null; // null: none pinned, so Sarvam used its latest committed version
}

// The active plan's rates, from the call_pricing table (migration 021). Never hard-coded here: a price change is an
// edit to that table.
interface Pricing {
  plan: string;
  label: string;
  agent_rate_per_min: number;
  telephony_pulse_seconds: number;
  telephony_rate_per_pulse: number;
  gst_rate: number;
}

interface LiveCart {
  active: boolean;
  cart: CartLine[];
  cart_total: string;
  order_placed: boolean;
  tools?: ToolCall[];
  pricing?: Pricing | null;
}

// What a call this long costs, the same sums as the backend (app/phone/call_cost.py) and the Call Cost Calculator
// sheet: every started minute for the agent, every started pulse for telephony. GST not included.
function callCost(seconds: number, p: Pricing) {
  const s = Math.max(seconds, 0);
  const minutes = Math.ceil(s / 60);
  const pulses = Math.ceil(s / p.telephony_pulse_seconds);
  const agent = Math.round(minutes * p.agent_rate_per_min * 100) / 100;
  const telephony = Math.round(pulses * p.telephony_rate_per_pulse * 100) / 100;
  return { minutes, pulses, agent, telephony, total: Math.round((agent + telephony) * 100) / 100 };
}

const paise = (n: number) => `₹${n.toFixed(2)}`;

function clock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function storeFromUrl(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("store");
}

interface Line {
  role: "user" | "bot";
  text: string;
}

const ORB: Record<string, OrbState> = {
  idle: "idle",
  connecting: "connecting",
  connected: "connecting",
  listening: "listening",
  speaking: "speaking",
  error: "idle",
};

const STATUS: Record<string, string> = {
  idle: "Ready",
  connecting: "Connecting…",
  connected: "Connected",
  listening: "Listening",
  speaking: "Speaking",
  error: "Something went wrong",
};

function micError(error: unknown): string {
  // Only the browser's own microphone errors (DOMException) mean the mic; Sarvam's SDK also throws a "NotFoundError"
  // when the agent can't be found, which isn't a microphone problem.
  if (typeof DOMException !== "undefined" && error instanceof DOMException) {
    if (error.name === "NotAllowedError") return "Microphone access was blocked. Allow it in the browser and try again.";
    if (error.name === "NotFoundError") return "No microphone was found.";
    if (error.name === "NotReadableError") return "The microphone is being used by another app.";
  }
  if (error instanceof Error && error.name === "NotFoundError") {
    return `Sarvam couldn't find this agent (${error.message || "not found"}). Check SARVAM_APP_ID and that the agent has a committed version.`;
  }
  return error instanceof Error ? error.message : "Couldn't start the call.";
}

// Where the call's cost comes from. This page makes browser calls, which have no phone line, so their cost is the
// agent minutes alone. Below that, what the same minutes would cost on a phone call (agent + telephony pulses), the bill
// a real restaurant call runs up.
function CostBreakdown({ seconds, pricing }: { seconds: number; pricing: Pricing }) {
  const c = callCost(seconds, pricing);
  return (
    <dl className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 text-xs tabular-nums text-muted-foreground">
      <dt>Agent ({pricing.label})</dt>
      <dd className="text-right">
        {c.minutes} min × {paise(pricing.agent_rate_per_min)} = <span className="text-foreground">{paise(c.agent)}</span>
      </dd>
      <dt className="font-medium text-foreground">This browser call</dt>
      <dd className="text-right font-medium text-foreground">{paise(c.agent)}</dd>

      <dt className="col-span-2 mt-2 border-t pt-1.5 text-[11px] uppercase tracking-wide">If this were a phone call</dt>
      <dt>+ Telephony</dt>
      <dd className="text-right">
        {c.pulses} × {pricing.telephony_pulse_seconds}s pulse × {paise(pricing.telephony_rate_per_pulse)} ={" "}
        {paise(c.telephony)}
      </dd>
      <dt>Phone call total</dt>
      <dd className="text-right">{paise(c.total)}</dd>
      <dt className="col-span-2 mt-1 text-[11px]">Every started minute and pulse is billed. GST not included.</dt>
    </dl>
  );
}

function rupees(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

export function SarvamCall() {
  const [config, setConfig] = useState<SarvamConfig | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [store, setStore] = useState<string>("");
  const [language, setLanguage] = useState<"Hindi" | "English">("Hindi");
  const [state, setState] = useState<string>(AgentState.IDLE);
  const [error, setError] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [cart, setCart] = useState<LiveCart | null>(null);
  // When the call connected, and how long it has run (kept after hanging up, so the last call's length shows).
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [seconds, setSeconds] = useState(0);
  // The rates the backend sent with the live cart, kept after hanging up so the last call's cost stays on screen.
  const [pricing, setPricing] = useState<Pricing | null>(null);
  const [callVersion, setCallVersion] = useState<CallVersion | null>(null);
  const agentRef = useRef<ConversationAgent | null>(null);
  const transcriptRef = useRef<HTMLDivElement | null>(null);
  const toolsRef = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    fetch("/api/sarvam/config")
      .then((r) => r.json())
      .then((data: SarvamConfig) => {
        setConfig(data);
        // ?store=<slug> picks the restaurant, so a link can open straight on one; otherwise the first.
        const wanted = storeFromUrl();
        const pick = data.stores?.find((s) => s.slug === wanted) ?? data.stores?.[0];
        if (pick) setStore(pick.slug);
      })
      .catch(() => setConfigError("Couldn't reach the backend."));
  }, []);

  // Keep the picked restaurant in the address bar (?store=<slug>), so the tester sees which one it is and can share it.
  useEffect(() => {
    if (!store) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get("store") === store) return;
    url.searchParams.set("store", store);
    window.history.replaceState(window.history.state, "", url);
  }, [store]);

  // Hang up if the page goes away mid-call.
  useEffect(() => () => void agentRef.current?.stop().catch(() => {}), []);

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" });
  }, [lines]);

  const inCall = state !== AgentState.IDLE && state !== AgentState.ERROR;

  // The call clock: ticks while the call is on, stops (and keeps its last value) when it ends.
  useEffect(() => {
    if (!inCall || startedAt === null) return;
    const tick = () => setSeconds((Date.now() - startedAt) / 1000);
    tick();
    const timer = setInterval(tick, 500);
    return () => clearInterval(timer);
  }, [inCall, startedAt]);

  useEffect(() => {
    toolsRef.current?.scrollTo({ top: toolsRef.current.scrollHeight, behavior: "smooth" });
  }, [cart?.tools?.length]);

  // The cart Samvaad's tools are building, shown live while the guest talks.
  useEffect(() => {
    if (!inCall) return;
    const timer = setInterval(async () => {
      const id = agentRef.current?.getInteractionId();
      if (!id) return;
      try {
        const response = await fetch(`/api/sarvam/cart/${encodeURIComponent(id)}`, { cache: "no-store" });
        if (response.ok) {
          const data: LiveCart = await response.json();
          setCart(data);
          if (data.pricing) setPricing(data.pricing);
        }
      } catch {
        /* the next tick tries again */
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [inCall]);

  const start = useCallback(async () => {
    if (!config?.enabled || !store) return;
    setError(null);
    setLines([]);
    setCart(null);
    setStartedAt(null);
    setSeconds(0);
    setPricing(null);
    setCallVersion(null);
    setState(AgentState.CONNECTING);
    const userIdentifier = `web-${crypto.randomUUID()}`;
    try {
      const agent = new ConversationAgent({
        apiKey: "", // the backend adds the key
        baseUrl: "/api/sarvam/",
        audioInterface: new BrowserAudioInterface(16000),
        config: {
          org_id: config.org_id,
          workspace_id: config.workspace_id,
          app_id: config.app_id,
          ...(config.version ? { version: Number(config.version) } : {}),
          user_identifier: userIdentifier,
          user_identifier_type: "custom",
          interaction_type: InteractionType.CALL,
          input_sample_rate: 16000,
          output_sample_rate: 16000,
          // store_name too, so the greeting names the picked restaurant before start_call has answered
          // (Samvaad's own default for it is a fixed restaurant).
          agent_variables: {
            store_slug: store,
            store_name: config.stores.find((s) => s.slug === store)?.name ?? store,
            channel: "browser",
            language,
          },
        },
        stateCallback: (next) => setState(next),
        transcriptCallback: async (msg) => {
          const role = String(msg.role) === "user" ? "user" : "bot";
          setLines((prev) => [...prev, { role, text: msg.content }]);
        },
        endCallback: async () => {
          agentRef.current = null;
          setState(AgentState.IDLE);
        },
      });
      agentRef.current = agent;
      await agent.start();
      if (!(await agent.waitForConnect(15))) throw new Error("Sarvam didn't answer in time. Try again.");
      setStartedAt(Date.now()); // Sarvam bills from the connected call, so the clock starts here
      fetch(`/api/sarvam/version/${encodeURIComponent(userIdentifier)}`, { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : null))
        .then((v: CallVersion | null) => setCallVersion(v))
        .catch(() => {});
    } catch (e) {
      await agentRef.current?.stop().catch(() => {});
      agentRef.current = null;
      setState(AgentState.IDLE);
      setError(micError(e));
    }
  }, [config, store, language]);

  const stop = useCallback(async () => {
    await agentRef.current?.stop().catch(() => {});
    agentRef.current = null;
    setState(AgentState.IDLE);
  }, []);

  const current = config?.stores.find((s) => s.slug === store);
  const total = cart?.cart.reduce((sum, line) => sum + line.price * line.quantity, 0) ?? 0;

  if (configError) return <p className="p-8 text-center text-destructive">{configError}</p>;
  if (!config) return <p className="p-8 text-center text-muted-foreground">Loading…</p>;
  if (!config.enabled) {
    return (
      <p className="mx-auto max-w-md p-8 text-center text-muted-foreground">
        Sarvam calling isn&apos;t set up on the backend yet. Set SARVAM_API_KEY, SARVAM_ORG_ID, SARVAM_WORKSPACE_ID and
        SARVAM_APP_ID (see SARVAM_SETUP.md).
      </p>
    );
  }

  return (
    <div className="mx-auto grid w-full max-w-5xl gap-6 px-4 py-8 md:grid-cols-[1.2fr_1fr]">
      <section className="flex flex-col items-center gap-5 rounded-2xl border bg-card p-6">
        <div className="text-center">
          <p className="text-xs uppercase tracking-widest text-muted-foreground">Powered by Sarthi</p>
          <h1 className="mt-1 text-2xl font-semibold">{current ? `Call ${current.name}` : "Pick a restaurant"}</h1>
        </div>

        <div className="flex flex-wrap justify-center gap-2">
          {config.stores.map((s) => (
            <Button
              key={s.slug}
              size="sm"
              variant={s.slug === store ? "default" : "outline"}
              disabled={inCall}
              onClick={() => setStore(s.slug)}
            >
              {s.name}
            </Button>
          ))}
          {!config.stores.length && (
            <p className="text-sm text-muted-foreground">No restaurants with a phone store yet.</p>
          )}
        </div>

        <AgentOrb className="size-40" state={ORB[state] ?? "idle"} />
        <p className="text-sm text-muted-foreground" aria-live="polite">{STATUS[state] ?? state}</p>
        {startedAt !== null && (
          <div className="flex flex-col items-center gap-1.5">
            <div className="flex items-center gap-3 rounded-full border px-4 py-1.5 text-sm tabular-nums">
              <span className="flex items-center gap-1.5 font-medium">
                <Clock className="size-3.5" />
                {clock(seconds)}
                {!inCall && <span className="font-normal text-muted-foreground">(ended)</span>}
              </span>
              {pricing ? (
                <span className="font-semibold">{paise(callCost(seconds, pricing).agent)}</span>
              ) : (
                <span className="text-muted-foreground">cost: waiting for rates</span>
              )}
            </div>
            {pricing && <CostBreakdown seconds={seconds} pricing={pricing} />}
          </div>
        )}
        {callVersion && (
          <p
            className="text-xs text-muted-foreground"
            title={`From the signed call URL Sarvam returned (call ${callVersion.reference_id})`}
          >
            Samvaad agent version <span className="font-medium text-foreground">{callVersion.version}</span>
            {callVersion.asked_version === null ? " · Sarvam's latest committed" : ` · pinned (SARVAM_APP_VERSION)`}
          </p>
        )}

        <div className="flex gap-2">
          {(["Hindi", "English"] as const).map((l) => (
            <Button key={l} size="sm" variant={l === language ? "secondary" : "ghost"} disabled={inCall} onClick={() => setLanguage(l)}>
              {l}
            </Button>
          ))}
        </div>

        {inCall ? (
          <Button size="lg" variant="destructive" className="gap-2" onClick={() => void stop()}>
            <PhoneOff className="size-4" /> End call
          </Button>
        ) : (
          <Button size="lg" className="gap-2" disabled={!store} onClick={() => void start()}>
            <Phone className="size-4" /> Start call
          </Button>
        )}
        {error && <p className="max-w-sm text-center text-sm text-destructive">{error}</p>}

        <div ref={transcriptRef} className="h-56 w-full overflow-y-auto rounded-xl bg-muted/40 p-3 text-sm">
          {lines.length === 0 ? (
            <p className="text-center text-muted-foreground">The conversation shows up here.</p>
          ) : (
            lines.map((line, i) => (
              <p key={i} className={line.role === "user" ? "mb-2 text-right" : "mb-2"}>
                <span
                  className={
                    line.role === "user"
                      ? "inline-block rounded-2xl bg-primary px-3 py-1.5 text-primary-foreground"
                      : "inline-block rounded-2xl bg-background px-3 py-1.5"
                  }
                >
                  {line.text}
                </span>
              </p>
            ))
          )}
        </div>
      </section>

      <aside className="flex flex-col gap-3 rounded-2xl border bg-card p-6">
        <h2 className="flex items-center gap-2 font-semibold">
          <ShoppingBag className="size-4" /> Live order
        </h2>
        {!cart?.cart.length ? (
          <p className="text-sm text-muted-foreground">Items the agent adds appear here as you talk.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {cart.cart.map((line) => (
              <li key={`${line.id}-${line.variant ?? ""}`} className="flex justify-between gap-3">
                <span>
                  {line.quantity} × {line.name}
                  {line.variant ? <span className="text-muted-foreground"> ({line.variant})</span> : null}
                </span>
                <span className="tabular-nums">{rupees(line.price * line.quantity)}</span>
              </li>
            ))}
            <li className="mt-2 flex justify-between border-t pt-2 font-semibold">
              <span>Total</span>
              <span className="tabular-nums">{rupees(total)}</span>
            </li>
          </ul>
        )}
        {cart?.order_placed && (
          <p className="rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-700 dark:text-emerald-400">
            Order placed. The restaurant and the guest get it on WhatsApp.
          </p>
        )}

        <h2 className="mt-4 flex items-center gap-2 border-t pt-4 font-semibold">
          <Wrench className="size-4" /> Tools called
          {!!cart?.tools?.length && <span className="text-xs font-normal text-muted-foreground">({cart.tools.length})</span>}
        </h2>
        {!cart?.tools?.length ? (
          <p className="text-sm text-muted-foreground">Each tool Kabir calls shows here, with what it asked and got back.</p>
        ) : (
          <ol ref={toolsRef} className="flex max-h-96 flex-col gap-2 overflow-y-auto text-xs">
            {cart.tools.map((t, i) => {
              const args = Object.entries(t.args);
              const offset = startedAt !== null ? Math.max(t.at * 1000 - startedAt, 0) / 1000 : null;
              return (
                <li key={i} className={`rounded-lg border p-2 ${t.failed ? "border-destructive/50 bg-destructive/5" : "bg-muted/30"}`}>
                  <div className="flex items-center justify-between gap-2">
                    <code className="font-semibold">{t.tool}</code>
                    <span className="tabular-nums text-muted-foreground">
                      {offset !== null && `${clock(offset)} · `}
                      {t.ms} ms
                    </span>
                  </div>
                  {args.length > 0 && (
                    <p className="mt-1 break-words text-muted-foreground">
                      {args.map(([k, v]) => `${k}: ${v}`).join(" · ")}
                    </p>
                  )}
                  {t.result && <p className="mt-1 break-words">→ {t.result}</p>}
                </li>
              );
            })}
          </ol>
        )}
      </aside>
    </div>
  );
}
