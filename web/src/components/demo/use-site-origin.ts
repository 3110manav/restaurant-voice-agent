"use client";

import { useState, useSyncExternalStore } from "react";

import { guestPageUrl } from "@/lib/merchant-host";

const subscribe = () => () => {};
const configured = process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/+$/, "");

/**
 * The address QR codes should point at. NEXT_PUBLIC_SITE_URL wins (set it to the
 * deployed site); otherwise the page's own origin. The server render has no URL, so
 * it is empty until hydration — QR codes never encode a wrong host. The setter lets
 * the /demo page override it, e.g. with a LAN address for a phone.
 */
export function useSiteOrigin(): [string, (value: string) => void] {
  const detected = useSyncExternalStore(
    subscribe,
    () => configured || window.location.origin,
    () => ""
  );
  const [override, setOverride] = useState<string | null>(null);
  return [override ?? detected, setOverride];
}

/**
 * The page a QR code opens: a restaurant at its table, or a store (which has no table). On production
 * (NEXT_PUBLIC_MERCHANT_DOMAIN set) that is the restaurant's own subdomain; elsewhere `<origin>/r/<slug>`.
 */
export function restaurantLink(origin: string, slug: string, table?: string): string {
  return guestPageUrl(slug, { origin, table, rootDomain: process.env.NEXT_PUBLIC_MERCHANT_DOMAIN });
}
