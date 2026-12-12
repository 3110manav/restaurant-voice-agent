"use client";

import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { getSupabase, supabaseConfigured } from "@/lib/supabase";
import { formatPrice } from "@/lib/utils";

// ------------------------------------------------------------------- types --

type Restaurant = { id: string; name: string; slug: string; status: string };
type Status = "draft" | "menu_synced" | "live" | "paused";
type Integration = {
  id: string;
  restaurant_id: string;
  provider: string;
  environment: "sandbox" | "production";
  pos_restaurant_id: string;
  app_key_hint: string;
  app_secret_hint: string;
  access_token_hint: string;
  webhook_token_hint: string;
  status: Status;
  notes: string;
  last_menu_sync_at: string | null;
  last_error: string | null;
  credentials_updated_at: string;
  created_at: string;
  menu_sync_state?: "idle" | "running" | "failed";
  store_open?: boolean;
  store_reopens_at?: string | null;
  restaurants: { id: string; name: string; slug: string } | null;
};
type Webhook = {
  base_url: string | null;
  base_url_missing: boolean;
  client_authorization: string | null;
  base_url_with_token?: string | null;
  endpoints?: Record<string, string>;
  /** Where the token Petpooja sends comes from: a new one (shown once), one we entered, or the environment's shared one. */
  token_source?: "generated" | "entered" | "shared";
  shared_token_hint?: string | null;
};
type SharedTokens = { production: string | null; sandbox: string | null };
type Overview = {
  restaurants: Restaurant[];
  integrations: Integration[];
  encryption_ready: boolean;
  public_base_url_set: boolean;
  /** Last 4 characters of PETPOOJA_<ENV>_WEBHOOK_TOKEN, where it is set. */
  shared_webhook_tokens?: SharedTokens;
};
type MenuSummary = {
  dishes: { from_pos: number; available: number; out_of_stock: string[]; not_in_pos: number };
  addon_groups: { name: string; is_active: boolean; pos_addon_items: { name: string; price: number; is_available: boolean }[] }[];
  taxes: { name: string; rate: number; is_percentage: boolean; is_active: boolean }[];
  store_open: boolean;
  store_reopens_at: string | null;
  log: { kind: string; outcome: string; detail: string | null; created_at: string }[];
};
type TestOrder = {
  id: string;
  payment_ref: string;
  created_at: string;
  pos_relay_state: string | null;
  pos_order_id: string | null;
  pos_status: string | null;
  pos_error: string | null;
  total: number;
  pos_meta: { test_case?: number; test_label?: string; summary?: { total: number; tax: number; discount: number } };
};

const STATUSES: { value: Status; label: string; hint: string }[] = [
  { value: "draft", label: "Draft", hint: "Credentials saved; nothing synced yet" },
  { value: "menu_synced", label: "Menu synced", hint: "Menu and stock follow the POS; orders are NOT sent" },
  { value: "live", label: "Live", hint: "Every confirmed order is sent to the POS" },
  { value: "paused", label: "Paused", hint: "Nothing is sent to the POS" },
];
const NEW = "__new__";
const selectBase =
  "h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring dark:bg-input/30";
const selectClass = `${selectBase} w-full`;

// --------------------------------------------------------------- helpers --

function errorText(data: { detail?: unknown; error?: string }, fallback: string): string {
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((d: { loc?: string[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg}`.replace(/^: /, ""))
      .join("; ");
  }
  return data.error ?? fallback;
}

function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";
}

/** How this page proves it's HQ: the signed-in team admin's Google token (fresh on every call), or the break-glass key. */
type AdminAuth = { kind: "team" } | { kind: "key"; key: string };

async function authHeaders(auth: AdminAuth): Promise<Record<string, string>> {
  if (auth.kind === "key") return { "X-Admin-Key": auth.key };
  const { data } = await getSupabase().auth.getSession();
  return data.session ? { authorization: `Bearer ${data.session.access_token}` } : {};
}

function useAdminApi(auth: AdminAuth) {
  return useCallback(
    async <T,>(path: string, method = "GET", body?: object): Promise<T> => {
      const res = await fetch(`/api/admin/pos/${path}`, {
        method,
        cache: "no-store",
        headers: { ...(await authHeaders(auth)), "content-type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(errorText(data, `Request failed (${res.status})`));
      return data as T;
    },
    [auth]
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </label>
  );
}

function CopyRow({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <div className="flex gap-2">
        <code className="min-w-0 flex-1 rounded-md bg-muted px-2 py-1.5 text-xs break-all whitespace-pre-line">{value}</code>
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true))}
        >
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
    </div>
  );
}

function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-xl border bg-background">
      <header className="flex items-center justify-between gap-2 border-b px-4 py-2.5">
        <h3 className="text-sm font-semibold">{title}</h3>
        {action}
      </header>
      <div className="p-4">{children}</div>
    </section>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: string }) {
  return (
    <div className="rounded-xl border bg-background p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`mt-1 text-xl font-semibold ${tone ?? ""}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Dot({ status }: { status: Status }) {
  const color =
    status === "live" ? "bg-emerald-500" : status === "paused" ? "bg-amber-500" : status === "menu_synced" ? "bg-sky-500" : "bg-muted-foreground/40";
  return <span className={`inline-block size-2 shrink-0 rounded-full ${color}`} aria-hidden />;
}

// ------------------------------------------------ one-time token (overlay) --

function WebhookDialog({ webhook, onClose }: { webhook: Webhook; onClose: () => void }) {
  // No new token: Petpooja already has the one it will send, so this is for reference only.
  const known = !webhook.client_authorization;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4 sm:items-center">
      <div role="dialog" aria-modal className="w-full max-w-xl space-y-4 rounded-xl border bg-background p-5 shadow-xl">
        <div>
          <h2 className="text-base font-semibold">
            {known ? "Connected · nothing new to send Petpooja" : "Paste this into Petpooja → Configuration"}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {webhook.token_source === "shared" ? (
              <>
                Petpooja calls with our shared token (ends in <code>{webhook.shared_token_hint}</code>), which it already
                has. Ask them to push this restaurant&apos;s menu.
              </>
            ) : known ? (
              <>Saved the token Petpooja already has. Ask them to push this restaurant&apos;s menu.</>
            ) : (
              <>
                The token is shown <strong>only now</strong>. Save it in Petpooja before closing; if it&apos;s lost,
                generate a new one from Settings.
              </>
            )}
          </p>
        </div>
        {webhook.base_url ? (
          <CopyRow label="Base URL" value={webhook.base_url} />
        ) : (
          <p className="text-sm text-destructive">PUBLIC_BASE_URL isn&apos;t set on the API, so there&apos;s no Base URL yet.</p>
        )}
        {webhook.client_authorization && <CopyRow label="Client Authorization" value={webhook.client_authorization} />}
        <EndpointTable endpoints={webhook.endpoints} />
        {webhook.base_url_with_token && (
          <details className="text-xs">
            <summary className="cursor-pointer text-muted-foreground">Petpooja can&apos;t send the header? Use this Base URL instead</summary>
            <div className="pt-2">
              <CopyRow label="Base URL with token" value={webhook.base_url_with_token} />
            </div>
          </details>
        )}
        <div className="flex justify-end">
          <Button onClick={onClose}>{known ? "Done" : "I\u2019ve saved it in Petpooja"}</Button>
        </div>
      </div>
    </div>
  );
}

function EndpointTable({ endpoints }: { endpoints?: Record<string, string> }) {
  const rows: [string, string][] = [
    ...Object.entries(endpoints ?? {}),
    ["Type", "Menu Push"],
    ["Client Headers", "leave empty"],
    ["Enable Order Relay · Support addon on/off · Enable header in callback", "tick all three"],
  ];
  return (
    <div className="overflow-hidden rounded-lg border text-xs">
      {rows.map(([field, value]) => (
        <div key={field} className="grid grid-cols-[1fr_auto] gap-3 border-b px-3 py-1.5 last:border-b-0">
          <span className="text-muted-foreground">{field}</span>
          <code className="font-medium">{value}</code>
        </div>
      ))}
    </div>
  );
}

// -------------------------------------------------------- onboard wizard --

function OnboardWizard({
  api,
  restaurants,
  sharedTokens,
  onDone,
  onCancel,
}: {
  api: ReturnType<typeof useAdminApi>;
  restaurants: Restaurant[];
  sharedTokens?: SharedTokens;
  onDone: (integrationId: string, webhook: Webhook, note: string | null) => void;
  onCancel: () => void;
}) {
  // Opened from a restaurant's page on /team: that restaurant, with the restID the field agent collected.
  const [prefill] = useState(() => {
    const q = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
    return { restaurant: q.get("restaurant") ?? "", restId: q.get("rest_id") ?? "" };
  });
  const [step, setStep] = useState(1);
  const [restaurantId, setRestaurantId] = useState(() =>
    restaurants.some((r) => r.id === prefill.restaurant) ? prefill.restaurant : ""
  );
  const [environment, setEnvironment] = useState<"sandbox" | "production">("production");
  const [posId, setPosId] = useState(prefill.restId);
  const [appKey, setAppKey] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [webhookToken, setWebhookToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const restaurantLabel = restaurants.find((r) => r.id === restaurantId)?.name;
  const sharedHint = sharedTokens?.[environment] ?? null;
  const stepOneValid = Boolean(restaurantId);
  const stepTwoValid = posId.trim() && appKey.trim() && appSecret.trim() && accessToken.trim();

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const data = await api<{ integration: Integration; webhook: Webhook; owner_note: string | null }>(
        "integrations",
        "POST",
        {
          restaurant_id: restaurantId,
          provider: "petpooja",
          environment,
          pos_restaurant_id: posId,
          app_key: appKey,
          app_secret: appSecret,
          access_token: accessToken,
          webhook_token: webhookToken.trim() || null,
        }
      );
      setAppKey("");
      setAppSecret("");
      setAccessToken("");
      setWebhookToken("");
      onDone(data.integration.id, data.webhook, data.owner_note);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const steps = ["Restaurant", "Petpooja credentials", "Review"];
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">Connect Petpooja</h2>
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      <ol className="grid grid-cols-3 gap-2">
        {steps.map((label, i) => (
          <li
            key={label}
            className={`rounded-lg border px-3 py-2 text-xs ${step === i + 1 ? "border-primary bg-primary/5 font-medium" : step > i + 1 ? "text-foreground" : "text-muted-foreground"}`}
          >
            <span className="mr-1 font-mono">{i + 1}</span> {label}
          </li>
        ))}
      </ol>

      <form onSubmit={save} autoComplete="off" className="rounded-xl border bg-background p-5">
        {step === 1 && (
          <div className="space-y-4">
            <Field
              label="Restaurant"
              hint="Restaurants are added by the field team on /team (or sign up themselves). This connects one to its Petpooja."
            >
              <select className={selectClass} value={restaurantId} onChange={(e) => setRestaurantId(e.target.value)}>
                <option value="" disabled>
                  Pick a restaurant
                </option>
                {restaurants.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.slug}){r.status === "draft" ? " · draft" : ""}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              label="Petpooja account"
              hint="Always Live kitchen for a real restaurant. The test account is only for Sarthi's own certification restaurant."
            >
              <div className="flex gap-2">
                {(["production", "sandbox"] as const).map((env) => (
                  <button
                    key={env}
                    type="button"
                    onClick={() => setEnvironment(env)}
                    className={`flex-1 rounded-lg border px-3 py-2 text-left text-sm ${environment === env ? "border-primary bg-primary/5" : ""}`}
                  >
                    <span className="font-medium">{env === "production" ? "Live kitchen" : "Test account (sandbox)"}</span>
                    <span className="block text-xs text-muted-foreground">
                      {env === "sandbox" ? "Petpooja's sandbox; nothing reaches a kitchen" : "Real orders go to the restaurant's Petpooja"}
                    </span>
                  </button>
                ))}
              </div>
            </Field>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <Field
              label="Restaurant Code (mapping code)"
              hint="From Petpooja's mail: the 'Restaurant Code' like vmz2rt0y, not the numeric Petpooja Restaurant id. Sent with every order."
            >
              <Input value={posId} onChange={(e) => setPosId(e.target.value)} placeholder="vmz2rt0y" />
            </Field>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="App key">
                <Input type="password" value={appKey} onChange={(e) => setAppKey(e.target.value)} autoComplete="off" />
              </Field>
              <Field label="App secret">
                <Input type="password" value={appSecret} onChange={(e) => setAppSecret(e.target.value)} autoComplete="off" />
              </Field>
              <Field label="Access token">
                <Input type="password" value={accessToken} onChange={(e) => setAccessToken(e.target.value)} autoComplete="off" />
              </Field>
            </div>
            <p className="rounded-lg bg-muted/60 p-3 text-xs text-muted-foreground">
              Petpooja → Configuration (secret and token are behind &ldquo;Tap to see&rdquo;). They&apos;re encrypted before
              they&apos;re saved and are never shown again.
            </p>
            <Field
              label="Webhook token Petpooja already has (optional)"
              hint={
                sharedHint
                  ? `Leave empty: Petpooja calls with our shared token (ends in ${sharedHint}). Fill only if they were given a different one for this restaurant.`
                  : "The Bearer token we already sent Petpooja. Leave empty to get a new one to send them."
              }
            >
              <Input
                type="password"
                value={webhookToken}
                onChange={(e) => setWebhookToken(e.target.value)}
                autoComplete="off"
                placeholder="ppwh_…"
              />
            </Field>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-2 text-sm">
            <p>
              <span className="text-muted-foreground">Restaurant:</span> {restaurantLabel}
            </p>
            <p>
              <span className="text-muted-foreground">Environment:</span> <span className="capitalize">{environment}</span>
            </p>
            <p>
              <span className="text-muted-foreground">restID:</span> <code>{posId}</code>
            </p>
            <p>
              <span className="text-muted-foreground">Credentials:</span> app key ••••{appKey.slice(-4)}, secret ••••
              {appSecret.slice(-4)}, token ••••{accessToken.slice(-4)}
            </p>
            <p>
              <span className="text-muted-foreground">Webhook token:</span>{" "}
              {webhookToken.trim()
                ? `the one Petpooja has, ••••${webhookToken.trim().slice(-4)}`
                : sharedHint
                  ? `shared, ••••${sharedHint}`
                  : "a new one, shown next"}
            </p>
            <p className="pt-2 text-xs text-muted-foreground">
              {webhookToken.trim() || sharedHint
                ? "Petpooja already has our Base URL and token: nothing new to send them."
                : "Next you\u2019ll get the Base URL, Client Authorization and endpoint names to paste into Petpooja."}
            </p>
          </div>
        )}

        {error && <p className="mt-4 text-sm text-destructive">{error}</p>}
        <div className="mt-5 flex justify-between gap-2">
          <Button type="button" variant="outline" disabled={step === 1} onClick={() => setStep((s) => s - 1)}>
            Back
          </Button>
          {step < 3 ? (
            <Button
              type="button"
              disabled={step === 1 ? !stepOneValid : !stepTwoValid}
              onClick={() => setStep((s) => s + 1)}
            >
              Continue
            </Button>
          ) : (
            <Button type="submit" disabled={busy}>
              {busy ? "Saving…" : "Save and encrypt"}
            </Button>
          )}
        </div>
      </form>
    </div>
  );
}

// ------------------------------------------------------- integration tabs --

function OverviewTab({ integration, summary }: { integration: Integration; summary: MenuSummary | null }) {
  const status = STATUSES.find((s) => s.value === integration.status);
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat
          label="Dishes available"
          value={summary ? `${summary.dishes.available} / ${summary.dishes.from_pos}` : "…"}
          hint={
            integration.menu_sync_state === "running"
              ? "Importing the menu…"
              : integration.last_menu_sync_at
                ? `Menu synced ${when(integration.last_menu_sync_at)}`
                : "No menu received yet"
          }
        />
        <Stat
          label="Store"
          value={integration.store_open === false ? "Closed" : "Open"}
          tone={integration.store_open === false ? "text-destructive" : "text-emerald-600 dark:text-emerald-400"}
          hint={
            integration.store_open === false && integration.store_reopens_at
              ? `Until ${when(integration.store_reopens_at)}`
              : "Switched from the POS"
          }
        />
        <Stat label="Orders to POS" value={status?.label ?? integration.status} hint={status?.hint} />
      </div>
      {integration.last_error && (
        <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">
          Last error: {integration.last_error}
        </p>
      )}
      <Panel title="Connection">
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs text-muted-foreground">restID</dt>
            <dd className="font-mono">{integration.pos_restaurant_id}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Credentials saved</dt>
            <dd>{when(integration.credentials_updated_at)}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">App key · secret · token</dt>
            <dd className="font-mono text-xs">
              ••••{integration.app_key_hint} · ••••{integration.app_secret_hint} · ••••{integration.access_token_hint}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Webhook token</dt>
            <dd className="font-mono text-xs">
              {integration.webhook_token_hint ? `••••${integration.webhook_token_hint}` : "shared (PETPOOJA_*_WEBHOOK_TOKEN)"}
            </dd>
          </div>
        </dl>
        {integration.notes && <p className="mt-3 text-xs text-muted-foreground">{integration.notes}</p>}
      </Panel>
    </div>
  );
}

function MenuTab({ summary }: { summary: MenuSummary | null }) {
  if (!summary) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const { dishes } = summary;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="From the POS" value={dishes.from_pos} />
        <Stat label="Out of stock" value={dishes.out_of_stock.length} tone={dishes.out_of_stock.length ? "text-amber-600" : ""} />
        <Stat label="Older dishes hidden" value={dishes.not_in_pos} hint="Not in the POS menu" />
      </div>
      {dishes.out_of_stock.length > 0 && (
        <Panel title="Switched off">
          <div className="flex flex-wrap gap-1.5">
            {dishes.out_of_stock.map((name) => (
              <Badge key={name} variant="outline">
                {name}
              </Badge>
            ))}
          </div>
        </Panel>
      )}
      <Panel title={`Add-ons (${summary.addon_groups.length} groups)`}>
        {summary.addon_groups.length === 0 ? (
          <p className="text-sm text-muted-foreground">None.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {summary.addon_groups.map((g) => (
              <div key={g.name} className="rounded-lg border p-3">
                <p className={`text-sm font-medium ${g.is_active ? "" : "line-through"}`}>{g.name}</p>
                <ul className="mt-1 space-y-0.5 text-xs">
                  {g.pos_addon_items.map((a) => (
                    <li key={a.name} className="flex justify-between gap-2">
                      <span className={a.is_available ? "" : "text-muted-foreground line-through"}>{a.name}</span>
                      <span className="text-muted-foreground">{formatPrice(a.price)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </Panel>
      <Panel title="Taxes">
        <div className="flex flex-wrap gap-1.5">
          {summary.taxes
            .filter((t) => t.is_active)
            .map((t) => (
              <Badge key={t.name} variant="secondary">
                {t.name} {t.rate}
                {t.is_percentage ? "%" : ""}
              </Badge>
            ))}
        </div>
      </Panel>
    </div>
  );
}

function ActivityTab({ summary }: { summary: MenuSummary | null }) {
  if (!summary) return <p className="text-sm text-muted-foreground">Loading…</p>;
  return (
    <div className="rounded-xl border bg-background">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>When</TableHead>
            <TableHead>Call</TableHead>
            <TableHead>Result</TableHead>
            <TableHead>Detail</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {summary.log.length === 0 ? (
            <TableRow>
              <TableCell colSpan={4} className="text-center text-muted-foreground">
                Nothing from Petpooja yet.
              </TableCell>
            </TableRow>
          ) : (
            summary.log.map((l, i) => (
              <TableRow key={i}>
                <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{when(l.created_at)}</TableCell>
                <TableCell className="font-mono text-xs">{l.kind}</TableCell>
                <TableCell>
                  <Badge variant={l.outcome === "failed" || l.outcome === "rejected" ? "destructive" : "outline"}>
                    {l.outcome}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-md text-xs whitespace-normal text-muted-foreground">{l.detail}</TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>
    </div>
  );
}

const CASES: Record<number, string> = {
  1: "Items + tax",
  2: "Item with add-ons + tax",
  3: "Item with variation + tax",
  4: "Item with discount + tax",
  5: "Item with add-on and variation + tax",
};

function TestOrdersTab({ api, integration }: { api: ReturnType<typeof useAdminApi>; integration: Integration }) {
  const [orders, setOrders] = useState<TestOrder[] | null>(null);
  const [orderType, setOrderType] = useState<"delivery" | "pickup">("delivery");
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api<{ orders: TestOrder[] }>(`integrations/${integration.id}/test-orders`);
      setOrders(data.orders);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [api, integration.id]);

  useEffect(() => {
    let cancelled = false;
    api<{ orders: TestOrder[] }>(`integrations/${integration.id}/test-orders`)
      .then((data) => !cancelled && setOrders(data.orders))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [api, integration.id]);

  async function send(testCase: number) {
    setBusy(testCase);
    setError(null);
    try {
      const result = await api<{ state: string; error?: string }>(`integrations/${integration.id}/test-orders`, "POST", {
        case: testCase,
        order_type: orderType,
      });
      if (result.state !== "sent") setError(`Case ${testCase}: ${result.error ?? result.state}`);
    } catch (err) {
      setError(`Case ${testCase}: ${(err as Error).message}`);
    } finally {
      setBusy(null);
      load();
    }
  }

  const latest: Record<number, TestOrder | undefined> = {};
  for (const o of orders ?? []) {
    const c = o.pos_meta?.test_case;
    if (c && !latest[c] && o.pos_relay_state === "sent") latest[c] = o;
  }
  const mailText = Object.keys(CASES)
    .map((c) => {
      const o = latest[Number(c)];
      if (!o) return `${c}) ${CASES[Number(c)]}: not sent yet`;
      const theirs = o.pos_order_id ? `Petpooja order ${o.pos_order_id}, ` : "";
      return `${c}) ${CASES[Number(c)]}: ${theirs}client order id ${o.payment_ref}`;
    })
    .join("\n");

  return (
    <div className="space-y-4">
      <Panel
        title="Petpooja certification cases"
        action={
          <select
            className={selectBase}
            value={orderType}
            onChange={(e) => setOrderType(e.target.value as "delivery" | "pickup")}
            aria-label="Order type"
          >
            <option value="delivery">Delivery (H)</option>
            <option value="pickup">Pick up (P)</option>
          </select>
        }
      >
        <p className="mb-3 text-xs text-muted-foreground">
          Each case picks real dishes from this restaurant&apos;s POS menu, saves a test order and sends it to{" "}
          {integration.environment === "sandbox" ? "the sandbox" : "PRODUCTION"}. Check it in Petpooja&apos;s Order Listing.
        </p>
        <div className="divide-y rounded-lg border">
          {Object.entries(CASES).map(([c, label]) => {
            const o = latest[Number(c)];
            return (
              <div key={c} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <div className="min-w-0">
                  <p className="text-sm">
                    <span className="mr-2 font-mono text-muted-foreground">{c}</span>
                    {label}
                  </p>
                  {o && (
                    <p className="text-xs text-muted-foreground">
                      {o.pos_order_id ? `Petpooja #${o.pos_order_id} · ` : ""}client order id {o.payment_ref} ·{" "}
                      {o.pos_status ?? "placed"}
                      {o.pos_meta?.summary ? ` · total ${formatPrice(o.pos_meta.summary.total)}` : ""}
                    </p>
                  )}
                </div>
                <Button size="sm" variant={o ? "outline" : "default"} disabled={busy !== null} onClick={() => send(Number(c))}>
                  {busy === Number(c) ? "Sending…" : o ? "Send again" : "Send"}
                </Button>
              </div>
            );
          })}
        </div>
        {error && <p className="mt-3 text-sm text-destructive">{error}</p>}
      </Panel>

      <Panel title="For the reply to Petpooja">
        <CopyRow label="Order ids per case" value={mailText} />
      </Panel>

      <Panel title="All test orders" action={<Button size="sm" variant="ghost" onClick={load}>Refresh</Button>}>
        {!orders ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : orders.length === 0 ? (
          <p className="text-sm text-muted-foreground">None sent yet.</p>
        ) : (
          <div className="-mx-4 -mb-4">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>When</TableHead>
                  <TableHead>Case</TableHead>
                  <TableHead>Our ref</TableHead>
                  <TableHead>Petpooja</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {orders.map((o) => (
                  <TableRow key={o.id} className="align-top">
                    <TableCell className="whitespace-nowrap text-xs text-muted-foreground">{when(o.created_at)}</TableCell>
                    <TableCell className="text-xs">{o.pos_meta?.test_label ?? "—"}</TableCell>
                    <TableCell className="font-mono text-xs">{o.payment_ref}</TableCell>
                    <TableCell className="text-xs whitespace-normal">
                      {o.pos_relay_state === "sent" ? (
                        <span>
                          {o.pos_order_id ? `#${o.pos_order_id} · ` : "sent · "}
                          {o.pos_status ?? "placed"}
                        </span>
                      ) : (
                        <span className="text-destructive">{o.pos_error ?? o.pos_relay_state}</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right text-xs">
                      {formatPrice(o.pos_meta?.summary?.total ?? o.total)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function SettingsTab({
  api,
  integration,
  onChanged,
  onWebhook,
}: {
  api: ReturnType<typeof useAdminApi>;
  integration: Integration;
  onChanged: () => void;
  onWebhook: (webhook: Webhook) => void;
}) {
  const [secrets, setSecrets] = useState({ app_key: "", app_secret: "", access_token: "" });
  const [knownToken, setKnownToken] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  async function run(fn: () => Promise<unknown>, done: string) {
    setMessage(null);
    try {
      await fn();
      setMessage(done);
      onChanged();
    } catch (err) {
      setMessage((err as Error).message);
    }
  }

  return (
    <div className="space-y-4">
      <Panel title="Orders to the POS">
        <div className="grid gap-2 sm:grid-cols-2">
          {STATUSES.map((s) => (
            <button
              key={s.value}
              type="button"
              onClick={() => {
                if (s.value === "live" && integration.environment === "production" &&
                    !window.confirm("Every confirmed order of this restaurant will go to its kitchen POS. Go live?")) return;
                run(() => api(`integrations/${integration.id}`, "PATCH", { status: s.value }), `Status: ${s.label}`);
              }}
              className={`rounded-lg border px-3 py-2 text-left text-sm ${integration.status === s.value ? "border-primary bg-primary/5" : ""}`}
            >
              <span className="flex items-center gap-2 font-medium">
                <Dot status={s.value} /> {s.label}
              </span>
              <span className="block text-xs text-muted-foreground">{s.hint}</span>
            </button>
          ))}
        </div>
      </Panel>

      <Panel title="Replace credentials">
        <form
          autoComplete="off"
          className="grid gap-2 sm:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault();
            const changed = Object.fromEntries(Object.entries(secrets).filter(([, v]) => v.trim()));
            if (!Object.keys(changed).length) return;
            run(async () => {
              await api(`integrations/${integration.id}`, "PATCH", changed);
              setSecrets({ app_key: "", app_secret: "", access_token: "" });
            }, "Credentials replaced");
          }}
        >
          {(["app_key", "app_secret", "access_token"] as const).map((field) => (
            <Input
              key={field}
              type="password"
              placeholder={`New ${field.replace("_", " ")}`}
              aria-label={field}
              value={secrets[field]}
              onChange={(e) => setSecrets({ ...secrets, [field]: e.target.value })}
              autoComplete="off"
            />
          ))}
          <Button type="submit">Save</Button>
        </form>
        <p className="mt-2 text-xs text-muted-foreground">Blank fields keep the saved value.</p>
      </Panel>

      <Panel title="Webhook token">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            {integration.webhook_token_hint ? (
              <>
                Current token ends in <code>{integration.webhook_token_hint}</code>.
              </>
            ) : (
              <>Uses the shared token (PETPOOJA_{integration.environment.toUpperCase()}_WEBHOOK_TOKEN).</>
            )}{" "}
            A new one replaces it immediately, so update Petpooja&apos;s Client Authorization right after.
          </p>
          <Button
            variant="outline"
            onClick={() => {
              if (!window.confirm("The current token stops working right away. Generate a new one?")) return;
              run(async () => {
                const data = await api<{ webhook: Webhook }>(`integrations/${integration.id}/webhook-token`, "POST");
                onWebhook(data.webhook);
              }, "New token generated");
            }}
          >
            New webhook token
          </Button>
        </div>
        <form
          autoComplete="off"
          className="mt-3 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!knownToken.trim()) return;
            run(async () => {
              await api(`integrations/${integration.id}/webhook-token`, "POST", { token: knownToken.trim() });
              setKnownToken("");
            }, "Saved: Petpooja's token now works for this restaurant");
          }}
        >
          <Input
            type="password"
            className="min-w-0 flex-1"
            placeholder="Token Petpooja already has (ppwh_…)"
            value={knownToken}
            onChange={(e) => setKnownToken(e.target.value)}
            autoComplete="off"
          />
          <Button type="submit" variant="outline" disabled={!knownToken.trim()}>
            Use this token
          </Button>
        </form>
      </Panel>
      {message && <p className="text-sm text-muted-foreground">{message}</p>}
    </div>
  );
}

const TABS = ["Overview", "Menu", "Test orders", "Activity", "Settings"] as const;
type Tab = (typeof TABS)[number];

function IntegrationDetail({
  api,
  integration,
  onChanged,
  onWebhook,
}: {
  api: ReturnType<typeof useAdminApi>;
  integration: Integration;
  onChanged: () => void;
  onWebhook: (webhook: Webhook) => void;
}) {
  const [tab, setTab] = useState<Tab>("Overview");
  const [summary, setSummary] = useState<MenuSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    try {
      setSummary(await api<MenuSummary>(`integrations/${integration.id}/menu`));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [api, integration.id]);

  useEffect(() => {
    let cancelled = false;
    api<MenuSummary>(`integrations/${integration.id}/menu`)
      .then((data) => !cancelled && setSummary(data))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [api, integration.id]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{integration.restaurants?.name ?? "Unknown restaurant"}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="capitalize">{integration.provider}</span>
            <Badge variant={integration.environment === "production" ? "default" : "secondary"}>{integration.environment}</Badge>
            <span className="flex items-center gap-1">
              <Dot status={integration.status} /> {STATUSES.find((s) => s.value === integration.status)?.label}
            </span>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => { onChanged(); loadSummary(); }}>
            Refresh
          </Button>
          {/* Petpooja deprecated Fetch Menu (2 Dec): the menu arrives when "Menu Trigger" is pressed in Petpooja. */}
          <span className="self-center text-xs text-muted-foreground">
            {integration.menu_sync_state === "running" ? "Importing the menu…" : "Menu updates come from Petpooja's Menu Trigger"}
          </span>
        </div>
      </div>

      <nav className="flex gap-1 overflow-x-auto border-b" aria-label="Integration sections">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm whitespace-nowrap ${tab === t ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground"}`}
          >
            {t}
          </button>
        ))}
      </nav>
      {error && <p className="text-sm text-destructive">{error}</p>}

      {tab === "Overview" && <OverviewTab integration={integration} summary={summary} />}
      {tab === "Menu" && <MenuTab summary={summary} />}
      {tab === "Test orders" && <TestOrdersTab api={api} integration={integration} />}
      {tab === "Activity" && <ActivityTab summary={summary} />}
      {tab === "Settings" && (
        <SettingsTab api={api} integration={integration} onChanged={onChanged} onWebhook={onWebhook} />
      )}
    </div>
  );
}

// -------------------------------------------------------------------- page --

export default function OnboardingPage() {
  const [auth, setAuth] = useState<AdminAuth | null>(null);
  const [draft, setDraft] = useState("");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [webhook, setWebhook] = useState<Webhook | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(true);
  const api = useAdminApi(auth ?? { kind: "key", key: "" });

  const load = useCallback(async (using?: AdminAuth) => {
    const how = using ?? auth;
    if (!how) return false;
    try {
      const res = await fetch("/api/admin/pos/overview", { cache: "no-store", headers: await authHeaders(how) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(errorText(data, "Couldn't load"));
      setAuth(how);
      setError(null);
      setOverview(data);
      // Opened from /team for one restaurant: its connection if it has one, otherwise the wizard for it.
      const wanted = new URLSearchParams(window.location.search).get("restaurant");
      const existing = wanted ? (data as Overview).integrations.find((i) => i.restaurant_id === wanted && i.environment === "production") : null;
      setSelected((current) => current ?? (wanted ? (existing?.id ?? NEW) : (data.integrations[0]?.id ?? NEW)));
      return true;
    } catch (err) {
      setError((err as Error).message);
      setOverview(null);
      return false;
    }
  }, [auth]);

  // A Sarthi HQ admin signed in on /team gets straight in; anyone else sees the break-glass key form.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (supabaseConfigured()) {
        const { data } = await getSupabase().auth.getSession();
        if (data.session && !cancelled) await load({ kind: "team" });
      }
      if (!cancelled) setChecking(false);
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on open
  }, []);

  if (!overview) {
    if (checking) return <p className="p-6 text-sm text-muted-foreground">Checking your sign-in…</p>;
    return (
      <div className="flex min-h-[70vh] items-center justify-center p-4">
        <div className="w-full max-w-sm space-y-4 rounded-xl border bg-background p-6">
          <h1 className="text-lg font-semibold">POS integrations</h1>
          <p className="text-sm text-muted-foreground">
            For Sarthi HQ admins. <a href="/team" className="font-medium underline underline-offset-4">Sign in on the team page</a> with
            your Google account, then come back.
          </p>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">Use the platform admin key instead</summary>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void load({ kind: "key", key: draft });
              }}
              className="mt-3 space-y-3"
            >
              <Input
                type="password"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Admin key"
                aria-label="Admin key"
                autoComplete="off"
              />
              <Button type="submit" className="w-full">
                Open
              </Button>
            </form>
          </details>
        </div>
      </div>
    );
  }

  const current = overview.integrations.find((i) => i.id === selected);

  return (
    <div className="mx-auto w-full max-w-6xl p-4">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <h1 className="text-lg font-semibold">POS integrations</h1>
          <a href="/team" className="text-sm text-muted-foreground underline-offset-4 hover:underline">
            ← Team
          </a>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            setAuth(null);
            setDraft("");
            setOverview(null);
          }}
        >
          Lock
        </Button>
      </header>
      {!overview.encryption_ready && (
        <p className="mb-4 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">
          POS_ENCRYPTION_KEY isn&apos;t set on the API, so credentials can&apos;t be saved. Generate one with{" "}
          <code>python -m app.pos.crypto</code>.
        </p>
      )}
      {note && <p className="mb-4 text-sm text-muted-foreground">{note}</p>}

      <div className="grid gap-5 md:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="space-y-2">
          <Button className="w-full" variant={selected === NEW ? "default" : "outline"} onClick={() => setSelected(NEW)}>
            + Connect a restaurant
          </Button>
          <ul className="space-y-1">
            {overview.integrations.map((i) => (
              <li key={i.id}>
                <button
                  type="button"
                  onClick={() => setSelected(i.id)}
                  className={`w-full rounded-lg border px-3 py-2 text-left ${selected === i.id ? "border-primary bg-primary/5" : "border-transparent hover:bg-muted/60"}`}
                >
                  <span className="flex items-center gap-2 text-sm font-medium">
                    <Dot status={i.status} />
                    <span className="truncate">{i.restaurants?.name ?? "Unknown"}</span>
                  </span>
                  <span className="mt-0.5 block text-xs text-muted-foreground capitalize">
                    {i.provider} · {i.environment} · {i.pos_restaurant_id}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {overview.integrations.length === 0 && (
            <p className="px-1 text-xs text-muted-foreground">No restaurants connected to a POS yet.</p>
          )}
        </aside>

        <main className="min-w-0">
          {selected === NEW || !current ? (
            <OnboardWizard
              api={api}
              restaurants={overview.restaurants}
              sharedTokens={overview.shared_webhook_tokens}
              onCancel={() => setSelected(overview.integrations[0]?.id ?? NEW)}
              onDone={(id, hook, ownerNote) => {
                setWebhook(hook);
                setNote(ownerNote);
                setSelected(id);
                load();
              }}
            />
          ) : (
            <IntegrationDetail
              key={current.id}
              api={api}
              integration={current}
              onChanged={() => load()}
              onWebhook={setWebhook}
            />
          )}
        </main>
      </div>

      {webhook && <WebhookDialog webhook={webhook} onClose={() => setWebhook(null)} />}
    </div>
  );
}
