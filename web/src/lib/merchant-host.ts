/**
 * Merchant subdomains: `<slug>.sarthivoice.in` is that restaurant's guest page (the one at `/r/<slug>`).
 *
 * The root domain comes from NEXT_PUBLIC_MERCHANT_DOMAIN and is set on Production only. When it is unset
 * (dev, previews, localhost) nothing here changes a request or a link: guest pages stay at `/r/<slug>`.
 *
 * Kept free of imports so the proxy and a plain `node --test` can both load it.
 */

/** Our own subdomains: never a restaurant. The backend refuses these as new slugs too (app/owner_api.py). */
export const RESERVED_SUBDOMAINS: ReadonlySet<string> = new Set([
  "www",
  "dev",
  "api",
  "api-dev",
  "app",
  "admin",
  "owner",
  "hq",
  "mail",
  "email",
  "status",
  "docs",
  "help",
  "support",
  "blog",
  "staging",
  "test",
  "demo",
  "static",
  "assets",
  "cdn",
]);

// One DNS label: lowercase letters, digits and inner hyphens, at most 63 characters.
const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

/** "sarthivoice.in" from "  .SarthiVoice.in. " ; "" when unset. */
export function normaliseDomain(value: string | undefined | null): string {
  return (value ?? "").trim().toLowerCase().replace(/^\.+|\.+$/g, "");
}

/**
 * The restaurant slug a request's Host header names, or null when it names none: the root domain itself,
 * www and other reserved names, a deeper subdomain (x.dev.sarthivoice.in), another domain, or no root set.
 */
export function merchantSlugFromHost(host: string | null | undefined, rootDomain: string): string | null {
  const root = normaliseDomain(rootDomain);
  if (!root || !host) return null;
  const name = host.trim().toLowerCase().replace(/:\d+$/, "").replace(/\.$/, "");
  const suffix = `.${root}`;
  if (!name.endsWith(suffix)) return null;
  const label = name.slice(0, -suffix.length);
  if (!LABEL.test(label) || RESERVED_SUBDOMAINS.has(label)) return null;
  return label;
}

/**
 * Where a restaurant's guest page lives: `https://<slug>.<root>` when a merchant domain is set (and the slug
 * can be a subdomain), otherwise `<origin>/r/<slug>`. `table` adds the table number for QR codes.
 */
export function guestPageUrl(slug: string, options: { table?: string; origin?: string; rootDomain?: string } = {}): string {
  const root = normaliseDomain(options.rootDomain);
  const query = options.table ? `?table=${encodeURIComponent(options.table)}` : "";
  if (root && LABEL.test(slug) && !RESERVED_SUBDOMAINS.has(slug)) {
    return `https://${slug}.${root}/${query}`;
  }
  return `${options.origin ?? ""}/r/${slug}${query}`;
}
