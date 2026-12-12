import { AuthRequiredError } from "@/lib/owner-api";
import { getSupabase } from "@/lib/supabase";

export type TeamRole = "admin" | "field_agent";

export interface TeamMember {
  id: string;
  email: string;
  name: string;
  phone: string | null;
  role: TeamRole;
  active: boolean;
  signed_in: boolean;
  last_seen_at: string | null;
  created_at: string;
  restaurants?: number;
}

export type Stage = "changes_requested" | "submitted" | "verified" | "nda_sent" | "pos_pending" | "ready" | "live";

export interface Onboarding {
  owner_name: string;
  owner_phone: string;
  owner_email: string;
  address: string | null;
  city: string | null;
  pos_restaurant_id: string | null;
  uses_petpooja: boolean;
  notes: string;
  review_state: "submitted" | "changes_requested" | "verified";
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  owner_linked: boolean;
}

export interface Progress {
  id: string;
  name: string;
  slug: string;
  cuisine: string | null;
  status: "draft" | "live";
  created_at: string | null;
  source: "field" | "self_signup";
  stage: Stage;
  stage_label: string;
  onboarding: Onboarding | null;
  onboarded_by: { id: string; name: string } | null;
  checklist: {
    details: "submitted" | "changes_requested" | "verified";
    nda: "none" | "sent" | "signed";
    nda_signed_version: number | null;
    nda_pending_version: number | null;
    pos: "none" | "connected" | "live" | "not_needed";
    live: boolean;
  };
}

export interface Submission {
  name: string;
  cuisine: string;
  owner_name: string;
  owner_phone: string;
  owner_email: string;
  city: string;
  address: string;
  uses_petpooja: boolean;
  pos_restaurant_id: string;
  notes: string;
}

export type SignatureStyle = "great_vibes" | "allura" | "dancing_script";

export interface Nda {
  id: string;
  restaurant_id: string;
  version: number;
  title: string;
  body?: string;
  body_sha256?: string;
  template_version: number | null;
  change_note: string;
  status: "pending" | "signed" | "withdrawn";
  sent_at: string;
  signer_name: string | null;
  signature_style: SignatureStyle | null;
  signed_email?: string | null;
  signed_at: string | null;
  withdrawn_at: string | null;
}

export interface NdaTemplate {
  id: string;
  version: number;
  title: string;
  body: string;
  change_note: string;
  created_at: string;
}

/** The team member's way in: same Google sign-in as the owner portal, checked against HQ's team list. */
export class NotOnTeamError extends Error {}

async function teamFetch<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const supabase = getSupabase();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new AuthRequiredError("Sign in to continue");
  const res = await fetch(`/api/team/${path}`, {
    method: init.method ?? "GET",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    cache: "no-store",
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 401) {
    await supabase.auth.signOut();
    throw new AuthRequiredError(body.detail ?? "Your session has expired. Sign in again.");
  }
  const detail = typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`;
  if (res.status === 403 && path === "me") throw new NotOnTeamError(detail);
  if (!res.ok) throw new Error(detail);
  return body as T;
}

export const fetchMe = () => teamFetch<{ member: TeamMember }>("me").then((r) => r.member);
export const listMyRestaurants = () => teamFetch<{ restaurants: Progress[] }>("restaurants").then((r) => r.restaurants);
export const fetchRestaurant = (id: string) => teamFetch<{ restaurant: Progress }>(`restaurants/${id}`).then((r) => r.restaurant);
export const submitRestaurant = (input: Submission) =>
  teamFetch<{ restaurant: Progress }>("restaurants", { method: "POST", body: input }).then((r) => r.restaurant);
export const resubmitRestaurant = (id: string, input: Submission) =>
  teamFetch<{ restaurant: Progress }>(`restaurants/${id}`, { method: "PUT", body: input }).then((r) => r.restaurant);

export const listAllRestaurants = () => teamFetch<{ restaurants: Progress[] }>("hq/restaurants").then((r) => r.restaurants);
export const reviewRestaurant = (id: string, decision: "verified" | "changes_requested", note?: string) =>
  teamFetch<{ restaurant: Progress }>(`hq/restaurants/${id}/review`, { method: "POST", body: { decision, note } }).then((r) => r.restaurant);
export const setRestaurantStatus = (id: string, status: "draft" | "live") =>
  teamFetch<{ restaurant: Progress }>(`hq/restaurants/${id}/status`, { method: "POST", body: { status } }).then((r) => r.restaurant);
export const fetchRestaurantNdas = (id: string) =>
  teamFetch<{ ndas: Nda[]; draft: { title: string; body: string; template_version: number } | null }>(`hq/restaurants/${id}/nda`);
export const sendNda = (id: string, input: { title: string; body: string; change_note: string; template_version: number | null }) =>
  teamFetch<{ nda: Nda; restaurant: Progress }>(`hq/restaurants/${id}/nda`, { method: "POST", body: input });
export const withdrawNda = (id: string, ndaId: string) =>
  teamFetch<{ nda: Nda }>(`hq/restaurants/${id}/nda/${ndaId}/withdraw`, { method: "POST" });

export const fetchTemplate = () =>
  teamFetch<{ template: NdaTemplate | null; history: Omit<NdaTemplate, "body">[] }>("hq/nda-template");
export const saveTemplate = (input: { title: string; body: string; change_note: string }) =>
  teamFetch<{ template: NdaTemplate }>("hq/nda-template", { method: "POST", body: input }).then((r) => r.template);

export const listMembers = () => teamFetch<{ members: TeamMember[] }>("hq/members").then((r) => r.members);
export const addMember = (input: { email: string; name: string; phone?: string; role: TeamRole }) =>
  teamFetch<{ member: TeamMember }>("hq/members", { method: "POST", body: input }).then((r) => r.member);
export const updateMember = (id: string, patch: Partial<Pick<TeamMember, "name" | "phone" | "role" | "active">>) =>
  teamFetch<{ member: TeamMember }>(`hq/members/${id}`, { method: "PATCH", body: patch }).then((r) => r.member);

/** The steps a restaurant moves through, for progress tracks. `done` reads the checklist. */
export const STEPS: { key: string; label: string; done: (p: Progress) => boolean }[] = [
  { key: "details", label: "Details", done: () => true },
  { key: "verified", label: "Verified", done: (p) => p.checklist.details === "verified" },
  { key: "nda", label: "Agreement", done: (p) => p.checklist.nda === "signed" },
  { key: "pos", label: "POS", done: (p) => p.checklist.pos !== "none" },
  { key: "live", label: "Live", done: (p) => p.checklist.live },
];

/** What the agent or HQ should do next, in a sentence. */
export function nextStep(p: Progress, forHq: boolean): string {
  const owner = p.onboarding?.owner_name.split(" ")[0] ?? "the owner";
  switch (p.stage) {
    case "changes_requested":
      return forHq ? "Sent back to the agent to fix." : `HQ asked for a fix: ${p.onboarding?.review_note ?? "see the note"}.`;
    case "submitted":
      return forHq ? "Check the details and verify them." : "HQ is checking the details.";
    case "verified":
      return forHq ? "Send the agreement." : "HQ is preparing the agreement.";
    case "nda_sent":
      return forHq ? `Waiting for ${owner} to sign v${p.checklist.nda_pending_version}.` : `Remind ${owner} to sign the agreement.`;
    case "pos_pending":
      return forHq ? "Get the restaurant code and keys from Petpooja, then connect it." : "HQ is getting the keys from Petpooja.";
    case "ready":
      return forHq ? "Everything's in place. Switch it live." : "Ready to go live.";
    case "live":
      return p.checklist.nda_pending_version ? `Live · v${p.checklist.nda_pending_version} waiting for a signature.` : "Live and taking calls.";
  }
}

/** A WhatsApp link with a message ready to send (the person presses send themselves). */
export function whatsappLink(phone: string | null | undefined, text: string): string | null {
  const digits = (phone ?? "").replace(/\D/g, "");
  if (digits.length < 10) return null;
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}
