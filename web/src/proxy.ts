import { NextResponse, type NextRequest } from "next/server";

import { merchantSlugFromHost, normaliseDomain } from "@/lib/merchant-host";

const ROOT = normaliseDomain(process.env.NEXT_PUBLIC_MERCHANT_DOMAIN);

/**
 * Merchant subdomains (src/lib/merchant-host.ts). On `<slug>.<root>`:
 *   /             -> shows /r/<slug>, the address bar keeps the subdomain
 *   /r/<slug>     -> redirects to / on the same subdomain (one address per page)
 *   anything else -> redirects to the same path on the root domain, so a restaurant's subdomain never
 *                    shows the owner login or another restaurant's page
 * Every other host (the root domain, www, dev, *.vercel.app, localhost) passes through untouched, and so
 * does everything when NEXT_PUBLIC_MERCHANT_DOMAIN is unset.
 */
export function proxy(request: NextRequest) {
  const slug = merchantSlugFromHost(request.headers.get("host"), ROOT);
  if (!slug) return NextResponse.next();

  const url = request.nextUrl.clone();
  if (url.pathname === "/") {
    url.pathname = `/r/${slug}`;
    return NextResponse.rewrite(url);
  }
  if (url.pathname === `/r/${slug}`) {
    url.pathname = "/";
    return NextResponse.redirect(url);
  }
  return NextResponse.redirect(new URL(`${url.pathname}${url.search}`, `https://${ROOT}`));
}

export const config = {
  // Pages only: API routes, Next's own files and anything with a file extension (icons, images) are left alone,
  // so a guest page on a subdomain still loads its data from /api/... on that same subdomain.
  matcher: ["/((?!api/|_next/|.*\\..*).*)"],
};
