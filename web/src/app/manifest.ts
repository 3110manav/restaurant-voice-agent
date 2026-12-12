import type { MetadataRoute } from "next";

import { BRAND, HOME_DESCRIPTION, SITE_NAME } from "@/lib/seo";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: SITE_NAME,
    short_name: "Sarthi",
    description: HOME_DESCRIPTION,
    start_url: "/",
    display: "standalone",
    background_color: BRAND.charcoal,
    theme_color: BRAND.charcoal,
    lang: "en-IN",
    categories: ["business", "productivity"],
    icons: [
      { src: "/icon.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/brand/sarthi-icon.png", sizes: "1024x1024", type: "image/png", purpose: "any" },
    ],
  };
}
