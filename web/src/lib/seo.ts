/**
 * What search engines, answer engines (ChatGPT, Perplexity, Gemini, Claude) and link previews (WhatsApp, LinkedIn, X)
 * read about Sarthi Voice AI. Copy follows docs/brand/README.md: plain words, only what works today.
 */
import { normaliseDomain } from "@/lib/merchant-host";

/**
 * The site's public address, used for canonical links, the sitemap and absolute link-preview image URLs. The merchant
 * domain is the site's own root (restaurants live on its subdomains); NEXT_PUBLIC_SITE_URL is the fallback.
 */
function siteUrl(): string {
  const root = normaliseDomain(process.env.NEXT_PUBLIC_MERCHANT_DOMAIN);
  if (root) return `https://${root}`;
  return (process.env.NEXT_PUBLIC_SITE_URL || "https://sarthivoice.in").replace(/\/+$/, "");
}

export const SITE_URL = siteUrl();
export const SITE_NAME = "Sarthi Voice AI";
export const TAGLINE = "AI voice agents for MSMEs";
export const SLOGAN = "Your business, in the right direction.";

export const HOME_TITLE = "Sarthi Voice AI · AI phone ordering agent for restaurants";
export const HOME_DESCRIPTION =
  "Sarthi Voice AI answers every phone order for restaurants, cafés and pharmacies in Hindi, English or Hinglish, reads it back and sends the bill on WhatsApp. Petpooja integration. 14-day free trial.";

/** For link previews: short enough that WhatsApp shows all of it. */
export const SHARE_TITLE = "Sarthi Voice AI · Every phone order, answered.";
export const SHARE_DESCRIPTION =
  "An AI phone agent that answers every call, takes the order in Hindi or English and sends the bill on WhatsApp. 14-day free trial.";

export const KEYWORDS = [
  "AI phone ordering",
  "AI voice agent for restaurants",
  "restaurant phone order taking",
  "AI calling agent India",
  "AI receptionist for restaurants",
  "Hindi voice AI",
  "Hinglish voice agent",
  "phone orders on WhatsApp",
  "Petpooja integration",
  "missed calls restaurant",
  "voice AI for MSMEs",
  "pharmacy phone orders",
  "café phone orders",
  "Sarthi Voice AI",
  "Sarthi AI",
];

/** The brand's colours (docs/brand/tokens.json), for the browser UI and the link-preview image. */
export const BRAND = { charcoal: "#1C1C1E", saffron: "#F5A524", ivory: "#F6F4EF", mist: "#C9C6BF" } as const;

/** JSON for a <script type="application/ld+json">, with "<" escaped so no string can close the tag. */
export function jsonLd(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
