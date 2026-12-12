import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/seo";

// The public pages, for Google Search Console (submit https://sarthivoice.in/sitemap.xml). Restaurants' guest pages
// aren't listed while they show the menu only (lib/features.ts). lastModified is when the page's content last changed:
// update it with the page.
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: `${SITE_URL}/`, lastModified: "2026-12-12", changeFrequency: "weekly", priority: 1 },
    { url: `${SITE_URL}/privacy`, lastModified: "2026-12-09", changeFrequency: "yearly", priority: 0.3 },
    { url: `${SITE_URL}/terms`, lastModified: "2026-12-09", changeFrequency: "yearly", priority: 0.3 },
  ];
}
