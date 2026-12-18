import { getCallerPhone } from "@/lib/caller";
import { getSpeechChoice } from "@/lib/speech";

export interface CartLine {
  id: string;
  name: string;
  price: number;
  quantity: number;
  /** Size/portion (e.g. "Large", "Half") for dishes that come in several. */
  variant?: string;
  /** What the guest asked for on this dish ("Jain", "no onion"): a request for the kitchen, not a promise. */
  note?: string | null;
}

export interface ServiceLogEntry {
  type: string;
  details: string;
  notes: string;
}

export interface ChatResponse {
  reply: string;
  cart: CartLine[];
  service_log: ServiceLogEntry[];
}

export interface VoiceChatResponse extends ChatResponse {
  transcript: string;
  reply_audio_wav_base64: string | null;
}

export interface MenuVariant {
  name: string;
  price: number;
}

export type OrderRole = "food" | "side" | "drink" | "dessert";

export interface MenuItem {
  id: string;
  name: string;
  category: string;
  /** For dishes with sizes this is the cheapest size's price. */
  price: number;
  description: string;
  // Food-only fields (restaurant menu).
  veg?: boolean;
  spice_level?: string | null;
  ingredients?: string[];
  // Grocery-only field (quick-commerce catalog).
  brand?: string;
  // Multi-restaurant menus.
  variants?: MenuVariant[];
  long_description?: string;
  allergens?: string[];
  tags?: string[];
  /** Whether the agent may sell it: in stock AND (for a POS dish) switched on for calls by the owner. */
  is_available?: boolean;
  /** The POS's stock for the dish (Petpooja), apart from the owner's switch. */
  in_stock?: boolean;
  /** The owner's "Available" switch for phone orders (supabase/migrations/024_dish_sold_on_calls.sql). */
  sold_on_calls?: boolean;
  /** Set by the owner (supabase/migrations/007_owner_promotions.sql); the waiter recommends or mentions these. */
  is_bestseller?: boolean;
  is_new?: boolean;
  promo_note?: string;
  image_url?: string | null;
  knowledge_status?: "missing" | "ai_draft" | "approved";
  /** "Goes well with": other dishes on the menu, best first. The waiter suggests sides, drinks and desserts from it. */
  pairs_with?: string[];
  /** food / side / drink / dessert as the owner set it; null means worked out from the menu section. */
  order_role?: OrderRole | null;
  /** Set when the dish comes from the restaurant's POS: name, price, sizes and stock change there, not here. */
  pos_item_id?: string | null;
}

export interface CartMutationResponse {
  cart: CartLine[];
  message: string;
}

export interface AdminOrder {
  id: string;
  session_id: string;
  persona: string;
  items: CartLine[];
  total: number;
  status: string;
  created_at: string;
  table_no?: string | null;
}

export interface AdminRequest {
  id: string;
  session_id: string;
  persona: string;
  type: string;
  details: string;
  notes: string;
  status: string;
  created_at: string;
  resolved_at: string | null;
  table_no?: string | null;
}

export interface RestaurantInfo {
  slug: string;
  name: string;
  cuisine: string | null;
  tagline: string | null;
  agent_name: string;
  currency: string;
  accent_color: string | null;
  logo_url: string | null;
  theme_mode?: "light" | "dark" | null;
  corner_style?: "sharp" | "soft" | "round" | null;
  heading_style?: "modern" | "classic" | "bold" | null;
  gst_rate?: number | null;
  /** "restaurant", "kirana" or "pharmacy"; absent on older backends (treat as a restaurant). */
  business_type?: "restaurant" | "kirana" | "pharmacy";
  /** A demo store asks a caller for their number when a call starts (see lib/caller.ts). */
  demo_mode?: boolean;
}

/** Which restaurant (and table) a conversation belongs to; absent for the four legacy personas. */
export interface RestaurantContext {
  restaurant?: string;
  tableNo?: string | null;
  /** The English / हिन्दी toggle; the backend defaults to English when absent. */
  language?: Language;
}

/** "auto" is the default: the agent answers in the language the guest is using, Hindi, Hinglish or English. */
export type Language = "auto" | "en" | "hi";

async function parseOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const message =
      body.error ?? (typeof body.detail === "string" ? body.detail : undefined) ?? undefined;
    throw new Error(message ?? `Request failed with status ${res.status}`);
  }
  return res.json();
}

export async function sendChatMessage(
  sessionId: string,
  persona: string,
  message: string,
  ctx: RestaurantContext = {}
): Promise<ChatResponse> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      persona,
      message,
      restaurant: ctx.restaurant,
      table_no: ctx.tableNo,
      language: ctx.language,
      phone: getCallerPhone(),
    }),
  });
  return parseOrThrow(res);
}

export async function sendVoiceMessage(
  sessionId: string,
  persona: string,
  audio: Blob,
  ctx: RestaurantContext = {}
): Promise<VoiceChatResponse> {
  const formData = new FormData();
  formData.append("audio", audio, "recording.webm");
  const phone = getCallerPhone();
  if (phone) formData.append("phone", phone); // in the body, not the URL
  const speech = getSpeechChoice();

  const params = new URLSearchParams({ session_id: sessionId, persona });
  if (ctx.restaurant) params.set("restaurant", ctx.restaurant);
  if (ctx.tableNo) params.set("table_no", ctx.tableNo);
  if (ctx.language) params.set("language", ctx.language);
  if (speech) params.set("speech", speech);
  const res = await fetch(`/api/chat/voice?${params.toString()}`, {
    method: "POST",
    body: formData,
  });
  return parseOrThrow(res);
}

export async function fetchMenu(persona: string, restaurant?: string): Promise<MenuItem[]> {
  const params = new URLSearchParams({ persona });
  if (restaurant) params.set("restaurant", restaurant);
  const res = await fetch(`/api/menu?${params.toString()}`, { cache: "no-store" });
  const data = await parseOrThrow<{ items: MenuItem[] }>(res);
  return data.items;
}

export async function fetchRestaurant(slug: string): Promise<RestaurantInfo> {
  const res = await fetch(`/api/restaurants/${encodeURIComponent(slug)}`, { cache: "no-store" });
  return parseOrThrow(res);
}

export interface PhotoCredit {
  dish: string;
  credit: string;
  license: string | null;
  license_url: string | null;
  page: string | null;
}

export async function fetchPhotoCredits(slug: string): Promise<PhotoCredit[]> {
  const res = await fetch(`/api/restaurants/${encodeURIComponent(slug)}/credits`, { cache: "no-store" });
  return (await parseOrThrow<{ credits: PhotoCredit[] }>(res)).credits;
}

export async function addToCart(
  sessionId: string,
  persona: string,
  itemId: string,
  quantity = 1,
  opts: { restaurant?: string; variant?: string; tableNo?: string | null; suggested?: boolean } = {}
): Promise<CartMutationResponse> {
  const res = await fetch("/api/cart/add", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      persona,
      item_id: itemId,
      quantity,
      restaurant: opts.restaurant,
      variant: opts.variant,
      table_no: opts.tableNo,
      suggested: opts.suggested,
    }),
  });
  return parseOrThrow(res);
}

export async function removeFromCart(
  sessionId: string,
  persona: string,
  itemId: string,
  quantity = 1,
  opts: { restaurant?: string; variant?: string; tableNo?: string | null } = {}
): Promise<CartMutationResponse> {
  const res = await fetch("/api/cart/remove", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      persona,
      item_id: itemId,
      quantity,
      restaurant: opts.restaurant,
      variant: opts.variant,
      table_no: opts.tableNo,
    }),
  });
  return parseOrThrow(res);
}

export interface SessionStateResponse {
  cart: CartLine[];
  service_log: ServiceLogEntry[];
}

export async function fetchCart(
  sessionId: string,
  persona: string,
  restaurant?: string
): Promise<SessionStateResponse> {
  const params = new URLSearchParams({ session_id: sessionId, persona });
  if (restaurant) params.set("restaurant", restaurant);
  const res = await fetch(`/api/cart?${params.toString()}`, { cache: "no-store" });
  return parseOrThrow(res);
}

export async function fetchAdminOrders(): Promise<{ configured: boolean; orders: AdminOrder[] }> {
  const res = await fetch("/api/admin/orders", { cache: "no-store" });
  return parseOrThrow(res);
}

export async function fetchAdminRequests(): Promise<{
  configured: boolean;
  requests: AdminRequest[];
}> {
  const res = await fetch("/api/admin/requests", { cache: "no-store" });
  return parseOrThrow(res);
}

export async function resolveAdminRequest(id: string): Promise<AdminRequest> {
  const res = await fetch(`/api/admin/requests/${encodeURIComponent(id)}/resolve`, {
    method: "POST",
  });
  return parseOrThrow(res);
}

export interface LiveKitTokenResponse {
  configured: boolean;
  url: string | null;
  token: string | null;
  room: string | null;
}

export async function fetchLiveKitToken(
  sessionId: string,
  persona: string,
  ctx: RestaurantContext = {}
): Promise<LiveKitTokenResponse> {
  const res = await fetch("/api/livekit/token", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      persona,
      restaurant: ctx.restaurant,
      table_no: ctx.tableNo,
      language: ctx.language,
      phone: getCallerPhone(),
      speech: getSpeechChoice(),
    }),
  });
  return parseOrThrow(res);
}

// ------------------------------------------------------------- table QR pilot --

/** One guest's table session: the rounds sent to the kitchen and where the table is in its meal. */
export interface TableView {
  table_no: string | null;
  rounds: number;
  ordered: CartLine[];
  food_served: boolean;
  bill_requested: boolean;
  payment_method: "upi" | "counter" | null;
  rating: number | null;
  people: number;
  unsent: CartLine[];
}

export interface TableBill {
  lines: { id: string; name: string; variant: string | null; quantity: number; price: number; line_total: number }[];
  subtotal: number;
  gst_rate: number;
  gst: number;
  total: number;
  people: number;
  share: number;
  upi_link: string | null;
  payee: string;
}

export interface TableSuggestion {
  id: string;
  name: string;
  price: number;
  role: "drink" | "side" | "dessert";
  reason: string;
}

export interface TableContext {
  sessionId: string;
  restaurant: string;
  tableNo: string | null;
}

function tableBody(ctx: TableContext, extra: Record<string, unknown> = {}) {
  return JSON.stringify({ session_id: ctx.sessionId, restaurant: ctx.restaurant, table_no: ctx.tableNo, ...extra });
}

async function tablePost<T>(path: string, ctx: TableContext, extra: Record<string, unknown> = {}): Promise<T> {
  const res = await fetch(`/api/table/${path}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: tableBody(ctx, extra),
  });
  return parseOrThrow(res);
}

async function tableGet<T>(path: string, ctx: TableContext): Promise<T> {
  const params = new URLSearchParams({ session_id: ctx.sessionId, restaurant: ctx.restaurant });
  if (ctx.tableNo) params.set("table_no", ctx.tableNo);
  const res = await fetch(`/api/table/${path}?${params.toString()}`, { cache: "no-store" });
  return parseOrThrow(res);
}

export const openTable = (ctx: TableContext) => tablePost<TableView>("open", ctx);
export const fetchTableState = (ctx: TableContext) => tableGet<TableView>("state", ctx);
export const sendToKitchen = (ctx: TableContext) =>
  tablePost<{ round: number; lines: CartLine[]; table: TableView }>("send", ctx);
export const markFoodServed = (ctx: TableContext) => tablePost<TableView>("served", ctx);
export const fetchTableBill = (ctx: TableContext, people: number) => tablePost<TableBill>("bill", ctx, { people });
export const payForTable = (
  ctx: TableContext,
  payment: { method: "upi" | "counter"; name?: string; phone?: string; offers_opt_in: boolean }
) => tablePost<TableView>("pay", ctx, payment);
export const sendTableFeedback = (ctx: TableContext, rating: number, message?: string) =>
  tablePost<{ review_url: string | null }>("feedback", ctx, { rating, message });
export const fetchTableSuggestion = (ctx: TableContext) =>
  tableGet<{ suggestion: TableSuggestion | null }>("suggestion", ctx).then((r) => r.suggestion);
export const dismissTableSuggestion = (ctx: TableContext, dishId: string) =>
  tablePost<{ ok: boolean }>("suggestion/dismiss", ctx, { dish_id: dishId });

/** What in `cart` the kitchen hasn't been sent yet (mirrors app/table/service.py's unplaced). */
export function unsentLines(cart: CartLine[], ordered: CartLine[]): CartLine[] {
  const key = (line: CartLine) => `${line.id}|${(line.variant ?? "").trim().toLowerCase()}`;
  const sent = new Map<string, number>();
  for (const line of ordered) sent.set(key(line), (sent.get(key(line)) ?? 0) + line.quantity);
  const fresh: CartLine[] = [];
  for (const line of cart) {
    const already = sent.get(key(line)) ?? 0;
    sent.set(key(line), Math.max(already - line.quantity, 0));
    if (line.quantity > already) fresh.push({ ...line, quantity: line.quantity - already });
  }
  return fresh;
}
