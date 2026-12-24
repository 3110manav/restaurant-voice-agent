import type { AdminOrder, AdminRequest, CartLine, MenuItem, OrderRole } from "@/lib/api";
import type { CornerStyle, HeadingStyle, ThemeMode } from "@/lib/brand";
import { getSupabase } from "@/lib/supabase";
import type { Nda, SignatureStyle } from "@/lib/team-api";

export interface OwnerRestaurant {
  id: string;
  slug: string;
  name: string;
  cuisine: string | null;
  tagline: string | null;
  agent_name: string;
  accent_color: string | null;
  status: "draft" | "live";
  /** "restaurant", "pharmacy" or "kirana": a pharmacy gets the prescription review screen. */
  business_type?: string | null;
  /** "hq": a Sarthi HQ admin looking at a client's restaurant, read-only. */
  role?: "owner" | "manager" | "staff" | "hq";
  // Table QR pilot (supabase/migrations/003_table_pilot.sql); absent until that migration runs.
  logo_url?: string | null;
  theme_mode?: ThemeMode | null;
  corner_style?: CornerStyle | null;
  heading_style?: HeadingStyle | null;
  google_review_url?: string | null;
  upi_id?: string | null;
  upi_payee_name?: string | null;
  upi_is_merchant?: boolean | null;
  gst_rate?: number | null;
  baseline_turn_minutes?: number | null;
  // What the waiter may suggest (migration 007); all on until the owner turns one off.
  suggest_pairings?: boolean | null;
  promote_bestsellers?: boolean | null;
  promote_new_items?: boolean | null;
  /** The agreement with Sarthi (migration 022): the latest signed version, and one waiting for a signature. */
  nda?: { signed_version: number | null; pending_version: number | null } | null;
}

export interface OwnerMenu {
  restaurant: OwnerRestaurant;
  categories: string[];
  dishes: MenuItem[];
  /** Categories with serving times: how the agent says them, and whether they are served at this moment. */
  serving?: Record<string, { times: string; now: boolean }>;
}

export interface DishInput {
  name?: string;
  category?: string;
  price?: number;
  is_veg?: boolean;
  spice_level?: string;
  is_available?: boolean;
  sold_on_calls?: boolean;
  is_bestseller?: boolean;
  is_new?: boolean;
  promo_note?: string;
  short_description?: string;
  long_description?: string;
  ingredients?: string[];
  allergens?: string[];
  tags?: string[];
  pairs_with?: string[];
  order_role?: OrderRole | null;
  variants?: { name: string; price: number }[];
}

export class AuthRequiredError extends Error {}

async function ownerFetch<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const supabase = getSupabase();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new AuthRequiredError("Log in to continue");

  const res = await fetch(`/api/owner/${path}`, {
    method: init.method ?? "GET",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    cache: "no-store",
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 401) {
    await supabase.auth.signOut();
    throw new AuthRequiredError(body.detail ?? "Your session has expired — log in again");
  }
  if (!res.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`);
  }
  return body as T;
}

export const listRestaurants = () =>
  ownerFetch<{ restaurants: OwnerRestaurant[] }>("restaurants").then((r) => r.restaurants);

export const listRestaurantsWithAccess = () =>
  ownerFetch<{ restaurants: OwnerRestaurant[]; hq: boolean }>("restaurants");

export interface Kpi {
  value: number | null;
  /** % change against the previous period of the same length (points, for conversion); null with nothing to compare. */
  change: number | null;
  amount?: number;
}

export interface OwnerOverview {
  days: number;
  from: string;
  to: string;
  kpis: {
    orders: Kpi;
    revenue: Kpi;
    avg_order: Kpi;
    /** Average length in seconds of a call that ended in an order; null without one. */
    order_call_seconds: Kpi;
    calls: Kpi;
    conversion: Kpi;
    time_saved_minutes: Kpi;
    dropped_carts: Kpi;
    open_tickets: Kpi;
  };
  series: { day: string; orders: number; revenue: number; calls: number }[];
  hours: { hour: number; orders: number }[];
  top_dishes: { name: string; quantity: number; revenue: number }[];
  channels: Record<string, number>;
  fulfilment: Record<string, number>;
  pos: {
    connected: boolean;
    sent: number;
    failed: number;
    cancelled: number;
    delivered: number;
    avg_accept_minutes: number | null;
  };
}

export const fetchOverview = (restaurantId: string, days: number) =>
  ownerFetch<OwnerOverview>(`restaurants/${restaurantId}/overview?days=${days}`);

export interface PosInfo {
  provider: string;
  environment: "sandbox" | "production";
  status: "draft" | "menu_synced" | "live" | "paused";
  last_menu_sync_at: string | null;
  menu_sync_state: string | null;
  store_open: boolean | null;
  store_reopens_at: string | null;
  last_error: string | null;
}

export const fetchPosInfo = (restaurantId: string) =>
  ownerFetch<{ integration: PosInfo | null }>(`restaurants/${restaurantId}/pos`).then((r) => r.integration);

export interface HqRestaurant {
  id: string;
  name: string;
  slug: string;
  status: string;
  orders_today: number;
  revenue_today: number;
  orders_7d: number;
  revenue_7d: number;
  calls_today: number;
  open_tickets: number;
  pos_failed: number;
  pos: { provider: string; environment: string; status: string; last_menu_sync_at: string | null; last_error: string | null; store_open: boolean | null }[];
}

export const fetchHqOverview = () =>
  ownerFetch<{ restaurants: HqRestaurant[] }>("hq/overview").then((r) => r.restaurants);

export const createRestaurant = (input: { name: string; cuisine?: string; starter_menu: boolean }) =>
  ownerFetch<{ restaurant: OwnerRestaurant; imported: { written: number; embedded: number } | null }>(
    "restaurants",
    { method: "POST", body: input }
  );

export const updateRestaurant = (id: string, patch: Partial<OwnerRestaurant>) =>
  ownerFetch<{ restaurant: OwnerRestaurant }>(`restaurants/${id}`, { method: "PATCH", body: patch });

export const retryPosOrder = (restaurantId: string, orderId: string) =>
  ownerFetch<{ state: string; pos_order_id?: string }>(`restaurants/${restaurantId}/orders/${orderId}/pos-retry`, {
    method: "POST",
  });

export type KitchenStep = "accepted" | "food_ready" | "dispatched" | "delivered" | "cancelled";

/** Move an order of a restaurant without a POS along; the guest gets the WhatsApp for that step. */
export const moveOrder = (
  restaurantId: string,
  orderId: string,
  input: { step: KitchenStep; prep_minutes?: number; rider_name?: string; rider_phone?: string; reason?: string }
) =>
  ownerFetch<{ order: BoardOrder & { next_steps: KitchenStep[] } }>(`restaurants/${restaurantId}/orders/${orderId}/step`, {
    method: "POST",
    body: input,
  });

/** The key a browser needs to sign up for order alarms on this phone; null when the server has no Web Push keys. */
export const fetchPushKey = () => ownerFetch<{ public_key: string | null }>("push/key");

export const subscribePush = (restaurantId: string, subscription: PushSubscriptionJSON) =>
  ownerFetch<{ subscribed: boolean }>(`restaurants/${restaurantId}/push/subscribe`, { method: "POST", body: subscription });

export const unsubscribePush = (restaurantId: string, endpoint: string) =>
  ownerFetch<{ subscribed: boolean }>(`restaurants/${restaurantId}/push/unsubscribe`, { method: "POST", body: { endpoint } });

export type DeliveryToday = { available: boolean; delivery_off_today: boolean };

/** "Pickup only today": delivery off until tomorrow morning (4 am); the agent says so from the next call. */
export const fetchDeliveryToday = (restaurantId: string) => ownerFetch<DeliveryToday>(`restaurants/${restaurantId}/delivery-today`);

export const setDeliveryToday = (restaurantId: string, deliveryOff: boolean) =>
  ownerFetch<DeliveryToday>(`restaurants/${restaurantId}/delivery-today`, { method: "PUT", body: { delivery_off: deliveryOff } });

/** The food-ready alarm rang but the food isn't ready yet: ring again in a few minutes, on every device. */
export const snoozeOrderAlarm = (restaurantId: string, orderId: string, minutes = 5) =>
  ownerFetch<{ order: BoardOrder }>(`restaurants/${restaurantId}/orders/${orderId}/snooze`, {
    method: "POST",
    body: { minutes },
  });

export const fetchOwnerMenu = (id: string) => ownerFetch<OwnerMenu>(`restaurants/${id}/menu`);

export const fetchOwnerNdas = (restaurantId: string) =>
  ownerFetch<{ ndas: Nda[] }>(`restaurants/${restaurantId}/nda`).then((r) => r.ndas);

export const signOwnerNda = (restaurantId: string, ndaId: string, input: { signer_name: string; signature_style: SignatureStyle }) =>
  ownerFetch<{ nda: Nda }>(`restaurants/${restaurantId}/nda/${ndaId}/sign`, { method: "POST", body: { ...input, agree: true } }).then(
    (r) => r.nda
  );

export const saveDish = (restaurantId: string, dishId: string | null, dish: DishInput) =>
  ownerFetch<{ dish: MenuItem; embedding_synced: boolean }>(
    dishId ? `restaurants/${restaurantId}/dishes/${dishId}` : `restaurants/${restaurantId}/dishes`,
    { method: dishId ? "PATCH" : "POST", body: dish }
  );

/** The menu page's switches, as they are after the owner's ticks. Only what changed is sent. */
export interface DishFlags {
  is_bestseller?: boolean;
  is_new?: boolean;
  /** A POS dish's "Available": sold on calls or not (its stock is the POS's). */
  sold_on_calls?: boolean;
  /** A dish of this menu's own: in stock or not. */
  is_available?: boolean;
}

/** Many dishes' switches in one request (one Save, not one request per tick). All or nothing. */
export const saveDishFlags = (restaurantId: string, changes: (DishFlags & { id: string })[]) =>
  ownerFetch<{ updated: number }>(`restaurants/${restaurantId}/dishes`, { method: "PATCH", body: { changes } });

export const deleteDish = (restaurantId: string, dishId: string) =>
  ownerFetch<{ deleted: string }>(`restaurants/${restaurantId}/dishes/${dishId}`, { method: "DELETE" });

export const syncEmbeddings = (restaurantId: string) =>
  ownerFetch<{ embedded: number; unchanged: number }>(`restaurants/${restaurantId}/embeddings/sync`, {
    method: "POST",
  });

export const listOwnerOrders = (restaurantId: string) =>
  ownerFetch<{ orders: AdminOrder[] }>(`restaurants/${restaurantId}/orders`).then((r) => r.orders);

// ------------------------------------------------------ calls and orders board --

/** Who is on the other end. The phone number arrives already masked ("+91 ••••• 2828"); a full one is never sent. */
export interface BoardCustomer {
  name: string | null;
  phone: string | null;
  /** True when the number is the caller ID from the phone network, false when the guest only said it. */
  verified: boolean;
  /** Orders from this customer in the list shown; more than one means a returning customer. */
  orders: number;
}

/** One line of a phone call: the guest, Arjun, or (from an older end tool) the whole call as one block. */
export interface TranscriptLine {
  role: "agent" | "user" | "call";
  text: string;
}

export interface BoardOrder {
  id: string;
  created_at: string;
  status: string;
  payment_status?: string | null;
  payment_ref?: string | null;
  channel: "call" | "whatsapp" | "table" | "web";
  fulfilment: "delivery" | "pickup" | "dine_in" | null;
  address: string | null;
  items: CartLine[];
  total: number;
  /** A wish about the whole order ("deliver after 8"); changes to one dish are on that item's note. */
  special_requests?: string | null;
  requests: { id: string; type: string; details: string; status: string; created_at: string }[];
  customer: BoardCustomer;
  /** The call the order came from; its transcript loads on demand (fetchCallDetail). */
  call: { id: string; outcome: string | null; started_at: string | null; ended_at: string | null } | null;
  /** The restaurant's POS (Petpooja): absent for restaurants that aren't connected. */
  pos_relay_state?: "pending" | "sending" | "sent" | "failed" | "skipped" | null;
  pos_status?: string | null;
  pos_order_id?: string | null;
  pos_error?: string | null;
  pos_meta?: {
    minimum_prep_time?: number;
    rider_name?: string;
    rider_phone_number?: string;
    cancel_reason?: string;
    test_label?: string;
    history?: { status: string; at: string; by?: string }[];
  } | null;
  /** What the kitchen can mark next, for a restaurant without a POS (empty when the POS moves the order). */
  next_steps?: KitchenStep[];
  /** An accepted order without a POS: when the food-ready alarm rings (accepted + prep time, or the end of a snooze). */
  ready_at?: string | null;
}

export interface DroppedCart {
  id: string;
  status: "abandoned" | "expired";
  opened_at: string;
  last_activity_at: string;
  items: CartLine[];
  total: number;
  fulfilment: string | null;
  address: string | null;
  special_requests: string | null;
  recovery_attempts: number;
  closed_reason: string | null;
  customer: BoardCustomer;
}

export interface FunnelDay {
  store_id: string;
  day: string;
  calls: number;
  ordered: number;
  callbacks: number;
  no_order: number;
  dropped_carts: number;
  dropped_value: number;
}

export type TicketCategory =
  | "complaint"
  | "refund"
  | "booking"
  | "order_status"
  | "order_change"
  | "speak_to_person"
  | "order_failed"
  | "other";

export const TICKET_CATEGORIES: Record<TicketCategory, string> = {
  complaint: "Complaint",
  refund: "Refund",
  booking: "Table booking",
  order_status: "Where is my order",
  order_change: "Change an order",
  speak_to_person: "Wants a person",
  order_failed: "Order not saved",
  other: "Other",
};

export interface TicketEvent {
  at: string;
  kind: "opened" | "started" | "no_answer" | "note" | "resolved" | "reopened" | "priority" | "category";
  text: string;
  by: string | null;
}

/** A support ticket in the Support list: a caller who needs a person (complaint, refund, booking…). */
export interface CallbackTicket {
  id: string;
  status: "open" | "in_progress" | "resolved";
  created_at: string;
  resolved_at: string | null;
  reason: string;
  category: TicketCategory;
  category_label: string;
  priority: "urgent" | "normal";
  /** Calls that went unanswered. */
  attempts: number;
  resolution: string | null;
  /** Masked; the full number comes only from fetchCallbackPhone, when the owner presses Call. */
  customer: BoardCustomer;
  can_call: boolean;
  order_ref: string | null;
  call_id: string | null;
  call_outcome: string | null;
}

/** One ticket opened in full: its history, its order and what was said on the call. */
export interface TicketDetail extends CallbackTicket {
  activity: TicketEvent[];
  order: { items: CartLine[]; total: number | null; status: string | null } | null;
  transcript: TranscriptLine[];
}

export type TicketStatusFilter = "waiting" | "resolved" | "all";

export interface TicketsPage {
  counts: { waiting: number; urgent: number; overdue: number; resolved_today: number; overdue_minutes: number };
  tickets: CallbackTicket[];
  page: number;
  has_more: boolean;
}

export const fetchTickets = (restaurantId: string, status: TicketStatusFilter, category: TicketCategory | null, page: number) => {
  const query = new URLSearchParams({ status, page: String(page) });
  if (category) query.set("category", category);
  return ownerFetch<TicketsPage>(`restaurants/${restaurantId}/tickets?${query}`);
};

export const fetchTicket = (restaurantId: string, ticketId: string) =>
  ownerFetch<TicketDetail>(`restaurants/${restaurantId}/tickets/${ticketId}`);

export type TicketAction = "start" | "no_answer" | "note" | "resolve" | "reopen" | "urgent" | "normal" | "category";

export const actOnTicket = (
  restaurantId: string,
  ticketId: string,
  body: { action: TicketAction; note?: string; category?: TicketCategory; notify_customer?: boolean }
) => ownerFetch<{ ticket: Partial<CallbackTicket> }>(`restaurants/${restaurantId}/tickets/${ticketId}/action`, { method: "POST", body });

export interface CallsBoard {
  orders: BoardOrder[];
  dropped_carts: DroppedCart[];
  funnel: FunnelDay[];
}

export const fetchCallbackPhone = (restaurantId: string, ticketId: string) =>
  ownerFetch<{ phone: string }>(`restaurants/${restaurantId}/callbacks/${ticketId}/phone`).then((r) => r.phone);

export const fetchCallsBoard = (restaurantId: string) => ownerFetch<CallsBoard>(`restaurants/${restaurantId}/board`);

export const listOwnerRequests = (restaurantId: string) =>
  ownerFetch<{ requests: AdminRequest[] }>(`restaurants/${restaurantId}/requests`).then((r) => r.requests);

export const resolveOwnerRequest = (restaurantId: string, requestId: string) =>
  ownerFetch<AdminRequest>(`restaurants/${restaurantId}/requests/${requestId}/resolve`, { method: "POST" });

// ------------------------------------------------------------- table QR pilot --

export type TableStatus = "ordering" | "food" | "long" | "eating" | "bill" | "paid";

export interface TonightTable {
  id: string;
  table_no: string | null;
  state: TableStatus;
  minutes: number | null;
  amount: number;
  rounds: number;
  payment_method: "upi" | "counter" | null;
}

export interface StageAverages {
  seated_to_ordered: number | null;
  ordered_to_food: number | null;
  food_to_bill: number | null;
  bill_to_paid: number | null;
  turn: number | null;
}

export interface Tonight {
  tables: TonightTable[];
  averages: StageAverages;
  sessions: number;
}

/** One guest of the restaurant, by phone number: every order they placed (call, WhatsApp, web) and table visits. */
export interface Customer {
  /** Opaque id for this guest's page; never their number. */
  key: string;
  customer_id: string | null;
  name: string | null;
  phone: string;
  orders: number;
  /** Total of their orders, cancelled ones left out. */
  spent: number;
  table_visits: number;
  channels: string[];
  first_seen_at: string | null;
  last_seen_at: string | null;
  last_address: string | null;
  offers_opt_in: boolean;
}

export interface CustomerOrder {
  id: string;
  created_at: string;
  ref: string | null;
  channel: string;
  fulfilment: string | null;
  status: string | null;
  payment_status: string | null;
  total: number;
  address: string | null;
  special_requests: string | null;
  items: { name: string; quantity: number; variant: string | null; note: string | null }[];
  call_id: string | null;
}

export interface CustomerHistory {
  customer: Customer;
  addresses: { line: string; area: string | null; landmark: string | null; is_default: boolean }[];
  orders: CustomerOrder[];
}

export const fetchCustomerHistory = (restaurantId: string, key: string) =>
  ownerFetch<CustomerHistory>(`restaurants/${restaurantId}/customers/by-key/${encodeURIComponent(key)}`);

export interface MonthlyReport {
  month: string;
  tables_served: number;
  table_orders: number;
  upsell_total: number;
  averages: StageAverages;
  baseline_turn_minutes: number | null;
  turn_saved_minutes: number | null;
  new_customers: number;
  new_customers_opted_in: number;
  ratings: number;
  average_rating: number | null;
  complaints: number;
}

export const fetchTonight = (restaurantId: string) => ownerFetch<Tonight>(`restaurants/${restaurantId}/tonight`);

export const markTableServed = (restaurantId: string, rowId: string) =>
  ownerFetch<{ ok: boolean }>(`restaurants/${restaurantId}/tables/${rowId}/served`, { method: "POST" });

export const markTablePaid = (restaurantId: string, rowId: string) =>
  ownerFetch<{ ok: boolean }>(`restaurants/${restaurantId}/tables/${rowId}/paid`, { method: "POST" });

export const closeTable = (restaurantId: string, rowId: string) =>
  ownerFetch<{ ok: boolean }>(`restaurants/${restaurantId}/tables/${rowId}/close`, { method: "POST" });

export const listCustomers = (restaurantId: string) =>
  ownerFetch<{ customers: Customer[] }>(`restaurants/${restaurantId}/customers`).then((r) => r.customers);

export interface ConversationSummary {
  session_id: string;
  started_at: string;
  last_at: string;
  turns: number;
  channels: string[];
  table_no: string | null;
  caller_phone: string | null;
  /** How the conversation began: the guest's first words. */
  preview: string;
}

export interface ConversationTurn {
  id: string;
  channel: string;
  speech: string | null;
  language: string | null;
  table_no: string | null;
  /** What the guest typed, or what speech recognition heard. */
  customer_text: string;
  agent_text: string;
  latency_ms: number | null;
  created_at: string;
}

export const listConversations = (restaurantId: string) =>
  ownerFetch<{ conversations: ConversationSummary[] }>(`restaurants/${restaurantId}/conversations`).then((r) => r.conversations);

export const getConversation = (restaurantId: string, sessionId: string) =>
  ownerFetch<{ turns: ConversationTurn[] }>(
    `restaurants/${restaurantId}/conversations/${encodeURIComponent(sessionId)}`
  ).then((r) => r.turns);

export const fetchMonthlyReport = (restaurantId: string, month?: string) =>
  ownerFetch<MonthlyReport>(`restaurants/${restaurantId}/report${month ? `?month=${encodeURIComponent(month)}` : ""}`);

export interface CustomerVisit {
  seated_at: string;
  table_no: string | null;
  ordered: { id: string; name: string; quantity: number; variant?: string; note?: string | null }[];
  bill_total: number | null;
  rating: number | null;
}

export const fetchCustomerVisits = (restaurantId: string, customerId: string) =>
  ownerFetch<{ customer: Customer; visits: CustomerVisit[] }>(`restaurants/${restaurantId}/customers/${customerId}/visits`).then(
    (r) => r.visits
  );

// The voice agent's own settings for one restaurant: its rule book and its WhatsApp numbers (app/agent_config.py).
export type AgentSettings = {
  rules: string;
  rules_updated_at: string | null;
  rules_limit: number;
  calls: {
    answering: boolean;
    calls_number: string | null;
    calls_numbers: string[];
    agent_name: string | null;
    alert_whatsapp: string | null;
    /** Given to guests who ask for the restaurant team on a call. null: the alert number is given instead. */
    team_whatsapp?: string | null;
    upi_id: string | null;
    upi_payee_name: string | null;
    /** false (with a UPI ID): guests pay by UPI first and reply DONE; the restaurant accepts once paid. */
    cod_available?: boolean;
    /** New orders on the alert number's WhatsApp too. Off by default: every order is on the dashboard. */
    order_updates_whatsapp?: boolean;
    /** Discount on phone orders: off, on every order, or only when the guest asks about an offer. */
    discount_mode?: DiscountMode;
    discount_percent?: number;
  } | null;
  whatsapp_sender: { own_number: boolean; number: string | null };
};

export type DiscountMode = "off" | "always" | "on_ask";

export const fetchAgentSettings = (restaurantId: string) =>
  ownerFetch<AgentSettings>(`restaurants/${restaurantId}/agent`);

export const saveAgentSettings = (
  restaurantId: string,
  patch: {
    rules?: string;
    alert_whatsapp?: string;
    team_whatsapp?: string;
    upi_id?: string;
    upi_payee_name?: string;
    cod_available?: boolean;
    order_updates_whatsapp?: boolean;
    discount_mode?: DiscountMode;
    discount_percent?: number;
  }
) =>
  ownerFetch<AgentSettings>(`restaurants/${restaurantId}/agent`, { method: "PUT", body: patch });

// ------------------------------------------------------------------- call log --

export type CallOutcome = "ordered" | "callback" | "abandoned" | "in_progress";

/** Who called. `phone` is masked; the full number comes only from fetchCallPhone. */
export interface CallCaller {
  name: string | null;
  phone: string | null;
  /** caller_id: from the phone network · given: the guest said it (no caller ID) · none: no number at all */
  source: "caller_id" | "given" | "none";
  /** No caller ID: a call from Samvaad's browser test bed. */
  test_call: boolean;
}

export interface CallLogRow {
  id: string;
  started_at: string;
  ended_at: string | null;
  seconds: number | null;
  outcome: CallOutcome;
  outcome_label: string;
  caller: CallCaller;
  order: { ref: string | null; total: number | null; dishes: number } | null;
  ticket: { category: string; status: string; urgent: boolean } | null;
  /** How many times the guest spoke. */
  turns: number;
  /** The guest's first words. */
  preview: string;
  /** What the call cost Sarthi (agent + telephony, GST not included). Sent to Sarthi HQ only; absent for owners. */
  cost?: CallCost | null;
}

export interface CallCost {
  agent: number;
  telephony: number;
  total: number;
  minutes: number | null;
  pulses: number | null;
  channel: string | null;
}

export interface CallLogDay {
  day: string;
  today: string;
  page: number;
  /** More calls on this day after this page (50 a page). */
  has_more: boolean;
  totals: {
    calls: number;
    ordered: number;
    callback: number;
    no_order: number;
    test_calls: number;
    order_value: number;
    average_seconds: number | null;
    total_minutes: number;
    /** The day's call cost to Sarthi. Sarthi HQ only. */
    cost?: { total: number; priced_calls: number };
  };
  calls: CallLogRow[];
}

export interface CallDetail extends Omit<CallLogRow, "order" | "ticket"> {
  order:
    | (NonNullable<CallLogRow["order"]> & {
        items: CartLine[];
        status: string | null;
        fulfilment: string | null;
        address: string | null;
      })
    | null;
  ticket: (NonNullable<CallLogRow["ticket"]> & { reason: string }) | null;
  end_reason: string | null;
  transcript: TranscriptLine[];
}

export const fetchCallLog = (restaurantId: string, day: string, outcome: CallOutcome | "all", page = 1) =>
  ownerFetch<CallLogDay>(
    `restaurants/${restaurantId}/calls?${new URLSearchParams({ day, outcome, page: String(page) })}`
  );

export const fetchCallDetail = (restaurantId: string, callId: string) =>
  ownerFetch<CallDetail>(`restaurants/${restaurantId}/calls/${callId}`);

export const fetchCallPhone = (restaurantId: string, callId: string) =>
  ownerFetch<{ phone: string }>(`restaurants/${restaurantId}/calls/${callId}/phone`).then((r) => r.phone);

// ------------------------------------------------------ pharmacy review (WhatsApp orders) --

export interface RxItem {
  name: string;
  strength?: string;
  form?: string;
  quantity: number;
  /** False when the customer didn't say how many: the pharmacist should check. */
  quantity_given?: boolean;
  unit?: string;
  note?: string;
}

export interface RxMedia {
  index: number;
  kind: "image" | "document" | "audio";
  mime: string | null;
  at: string | null;
  /** What the vision model read from a photo. */
  read: {
    kind: string;
    legible: boolean;
    medicines: { name: string; strength: string; form: string; quantity: number | null; confidence: string }[];
    patient_name?: string;
    doctor_name?: string;
  } | null;
  transcript: string | null;
  caption: string | null;
}

export interface RxOrder {
  id: string;
  short_code: string | null;
  status: "pending_review" | "confirmed" | "rejected" | "out_for_delivery" | "delivered" | string;
  items: RxItem[];
  total: number | null;
  created_at: string;
  customer_name: string | null;
  caller_phone: string | null;
  address: string | null;
  language: string | null;
  eta: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  media: RxMedia[];
}

export const listRxOrders = (restaurantId: string) =>
  ownerFetch<{ orders: RxOrder[]; eta_choices: string[] }>(`restaurants/${restaurantId}/pharmacy/orders`);

export const approveRxOrder = (
  restaurantId: string,
  orderId: string,
  body: { eta: string; total: number | null; note: string | null; items: RxItem[] }
) =>
  ownerFetch<{ order: RxOrder; customer_told: boolean }>(`restaurants/${restaurantId}/pharmacy/orders/${orderId}/approve`, {
    method: "POST",
    body,
  });

export const rejectRxOrder = (restaurantId: string, orderId: string, reason: string) =>
  ownerFetch<{ order: RxOrder; customer_told: boolean }>(`restaurants/${restaurantId}/pharmacy/orders/${orderId}/reject`, {
    method: "POST",
    body: { reason },
  });

export const markRxOrder = (restaurantId: string, orderId: string, status: "out_for_delivery" | "delivered") =>
  ownerFetch<{ order: RxOrder; customer_told: boolean }>(`restaurants/${restaurantId}/pharmacy/orders/${orderId}/status`, {
    method: "POST",
    body: { status },
  });

/** A prescription photo or PDF, as an object URL for <img> / a link (the request needs the owner's token). */
export async function fetchRxMedia(restaurantId: string, orderId: string, index: number): Promise<string> {
  const { data } = await getSupabase().auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new AuthRequiredError("Log in to continue");
  const res = await fetch(`/api/owner/restaurants/${restaurantId}/pharmacy/orders/${orderId}/media/${index}`, {
    headers: { authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Couldn't load the file (${res.status})`);
  }
  return URL.createObjectURL(await res.blob());
}

// When each menu category is served (breakfast 7-11:30), for restaurants without a POS (app/menu/timings.py).
export interface ServeWindow {
  from: string;
  to: string;
  /** 0 = Monday … 6 = Sunday; missing = every day. */
  days?: number[];
}

export interface CategoryTimes {
  id: string;
  name: string;
  serve_times: ServeWindow[];
}

export const fetchMenuTimings = (restaurantId: string) =>
  ownerFetch<{ categories: CategoryTimes[] }>(`restaurants/${restaurantId}/menu/timings`).then((r) => r.categories);

export const saveCategoryTimes = (restaurantId: string, categoryId: string, serveTimes: ServeWindow[]) =>
  ownerFetch<{ category: CategoryTimes }>(`restaurants/${restaurantId}/menu/categories/${categoryId}/timings`, {
    method: "PUT",
    body: { serve_times: serveTimes },
  });
