import { ImageResponse } from "next/og";

import { BRAND, SITE_URL } from "@/lib/seo";

/**
 * The picture WhatsApp, LinkedIn, X and Slack show when someone shares a Sarthi link. Generated once at build time
 * (a plain 1200×630 PNG, well under WhatsApp's ~300 KB limit) and used by every page that doesn't set its own.
 */
export const alt = "Sarthi AI: every phone order, answered. An AI phone agent for restaurants, cafés and pharmacies.";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

// The Speaking wheel (docs/brand: sarthi-icon.svg) without its tile: a saffron chariot wheel with white sound waves.
const WHEEL = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="6 18 96 84"><circle cx="46" cy="60" r="36" fill="none" stroke="${BRAND.saffron}" stroke-width="6"/><g stroke="${BRAND.saffron}" stroke-width="5" stroke-linecap="round"><line x1="46" y1="49" x2="46" y2="30"/><line x1="53.8" y1="52.2" x2="61.6" y2="44.4"/><line x1="57" y1="60" x2="76" y2="60"/><line x1="53.8" y1="67.8" x2="61.6" y2="75.6"/><line x1="46" y1="71" x2="46" y2="90"/><line x1="38.2" y1="67.8" x2="30.4" y2="75.6"/><line x1="35" y1="60" x2="16" y2="60"/><line x1="38.2" y1="52.2" x2="30.4" y2="44.4"/></g><circle cx="46" cy="60" r="7" fill="#FFFFFF"/><path d="M85.3 32.5 A48 48 0 0 1 85.3 87.5" fill="none" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/><path d="M92 21.4 A60 60 0 0 1 92 98.6" fill="none" stroke="#FFFFFF" stroke-width="6" stroke-linecap="round"/></svg>`;
const WHEEL_SRC = `data:image/svg+xml;base64,${Buffer.from(WHEEL).toString("base64")}`;

const HEADLINE = "Every phone order,";
const ACCENT = "answered.";
const LINE = "AI phone agent for restaurants, cafés & pharmacies";
const POINTS = ["Hindi, English & Hinglish", "Bill on WhatsApp", "Orders into Petpooja"];
const PILL = "14-day free trial";
const DOMAIN = new URL(SITE_URL).host;

/** Inter (the brand font) from Google Fonts, cut to the letters this image uses. Null when offline: the image then
 * uses the built-in font rather than failing the build. */
async function inter(weight: number, text: string): Promise<ArrayBuffer | null> {
  try {
    const css = await fetch(
      `https://fonts.googleapis.com/css2?family=Inter:wght@${weight}&text=${encodeURIComponent(text)}`,
      { cache: "force-cache" }
    ).then((r) => r.text());
    const url = css.match(/src: url\((.+?)\) format\('(opentype|truetype)'\)/)?.[1];
    if (!url) return null;
    return await fetch(url, { cache: "force-cache" }).then((r) => r.arrayBuffer());
  } catch {
    return null;
  }
}

export default async function Image() {
  const [bold, medium] = await Promise.all([
    inter(800, `Sarthi AI${HEADLINE}${ACCENT}${PILL}`),
    inter(500, `${LINE}${POINTS.join("")}${PILL}${DOMAIN}·`),
  ]);
  const fonts = [
    ...(bold ? [{ name: "Inter", data: bold, weight: 800 as const, style: "normal" as const }] : []),
    ...(medium ? [{ name: "Inter", data: medium, weight: 500 as const, style: "normal" as const }] : []),
  ];

  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "64px 72px",
          background: BRAND.charcoal,
          color: "#FFFFFF",
          fontFamily: "Inter",
          position: "relative",
        }}
      >
        {/* Saffron arcs on the right, as on the brand's leaflets. */}
        <div style={{ position: "absolute", right: -170, top: 95, display: "flex" }}>
          {[150, 230, 310].map((r) => (
            <div
              key={r}
              style={{
                position: "absolute",
                right: 0,
                top: 220 - r,
                width: r * 2,
                height: r * 2,
                borderRadius: r,
                border: `14px solid ${BRAND.saffron}`,
                opacity: 0.14,
              }}
            />
          ))}
        </div>

        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
            <img src={WHEEL_SRC} width={92} height={80} alt="" />
            <div style={{ display: "flex", fontSize: 50, fontWeight: 800, letterSpacing: -1.5 }}>Sarthi AI</div>
          </div>
          <div style={{ display: "flex", fontSize: 26, fontWeight: 500, color: BRAND.mist }}>{DOMAIN}</div>
        </div>

        <div style={{ display: "flex", flexDirection: "column" }}>
          <div style={{ display: "flex", fontSize: 92, fontWeight: 800, letterSpacing: -4, lineHeight: 1.02 }}>{HEADLINE}</div>
          <div style={{ display: "flex", fontSize: 92, fontWeight: 800, letterSpacing: -4, lineHeight: 1.02, color: BRAND.saffron }}>
            {ACCENT}
          </div>
          <div style={{ display: "flex", marginTop: 26, fontSize: 32, fontWeight: 500, color: BRAND.mist }}>{LINE}</div>
        </div>

        <div style={{ display: "flex", alignItems: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <div
              style={{
                display: "flex",
                padding: "12px 26px",
                borderRadius: 999,
                background: BRAND.saffron,
                color: BRAND.charcoal,
                fontSize: 26,
                fontWeight: 800,
              }}
            >
              {PILL}
            </div>
            <div style={{ display: "flex", fontSize: 26, fontWeight: 500, color: BRAND.mist }}>{POINTS.join("  ·  ")}</div>
          </div>
        </div>
      </div>
    ),
    { ...size, ...(fonts.length ? { fonts } : {}) }
  );
}
