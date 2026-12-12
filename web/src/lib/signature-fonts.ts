import { Allura, Dancing_Script, Great_Vibes } from "next/font/google";

import type { SignatureStyle } from "@/lib/team-api";

// The three calligraphy styles an owner picks their signature from. Self-hosted by next/font, so a signed
// agreement looks the same on every phone and in print.
const greatVibes = Great_Vibes({ weight: "400", subsets: ["latin"], display: "swap" });
const allura = Allura({ weight: "400", subsets: ["latin"], display: "swap" });
const dancingScript = Dancing_Script({ weight: "600", subsets: ["latin"], display: "swap" });

export const SIGNATURE_STYLES: { key: SignatureStyle; label: string; className: string; size: string }[] = [
  { key: "great_vibes", label: "Classic", className: greatVibes.className, size: "text-[40px]" },
  { key: "allura", label: "Elegant", className: allura.className, size: "text-[42px]" },
  { key: "dancing_script", label: "Casual", className: dancingScript.className, size: "text-[34px]" },
];

export function signatureFont(style: SignatureStyle | null | undefined) {
  return SIGNATURE_STYLES.find((s) => s.key === style) ?? SIGNATURE_STYLES[0];
}
