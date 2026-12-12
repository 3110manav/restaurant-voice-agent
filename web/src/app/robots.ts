import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/seo";

// Signed-in screens, the API and demo tools stay out of search. AI answer engines get the same rules as search
// engines, named explicitly so a crawler that only reads its own group still finds them.
const DISALLOW = ["/api/", "/owner", "/team", "/admin", "/demo", "/sarvam", "/chat/"];
const AI_CRAWLERS = [
  "GPTBot",
  "OAI-SearchBot",
  "ChatGPT-User",
  "ClaudeBot",
  "Claude-SearchBot",
  "Claude-User",
  "PerplexityBot",
  "Perplexity-User",
  "Google-Extended",
  "Applebot-Extended",
  "Bingbot",
  "CCBot",
];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: "*", allow: "/", disallow: DISALLOW },
      { userAgent: AI_CRAWLERS, allow: ["/", "/llms.txt"], disallow: DISALLOW },
    ],
    // No "Host:" line: Google ignores it and Search Console reports it as an error.
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
