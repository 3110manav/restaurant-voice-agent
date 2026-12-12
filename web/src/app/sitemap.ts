import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/seo";

// The public pages. Restaurants' guest pages aren't listed while they show the menu only (lib/features.ts).
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: SITE_URL, changeFrequency: "weekly", priority: 1 },
    { url: `${SITE_URL}/privacy`, changeFrequency: "yearly", priority: 0.3 },
    { url: `${SITE_URL}/terms`, changeFrequency: "yearly", priority: 0.3 },
  ];
}
