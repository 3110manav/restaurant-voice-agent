import { cn } from "@/lib/utils";

/**
 * The Speaking wheel (docs/brand/logos): a chariot wheel with sound waves. Drawn inline so it can be
 * animated and stays sharp. "dark" is for charcoal grounds (saffron wheel, white hub and waves); "light"
 * is for ivory (charcoal wheel, saffron-deep hub and waves). Geometry copied from the brand SVGs.
 */
export const WHEEL_SPOKES: [number, number, number, number][] = [
  [46, 49, 46, 30],
  [53.8, 52.2, 61.6, 44.4],
  [57, 60, 76, 60],
  [53.8, 67.8, 61.6, 75.6],
  [46, 71, 46, 90],
  [38.2, 67.8, 30.4, 75.6],
  [35, 60, 16, 60],
  [38.2, 52.2, 30.4, 44.4],
];
export const WAVE_PATHS = ["M85.3 32.5 A48 48 0 0 1 85.3 87.5", "M92.0 21.4 A60 60 0 0 1 92.0 98.6"];

/** Wheel (x 7–85) plus the outer wave (to x ≈ 109), squared up around the drawing. */
export const MARK_VIEWBOX = "6 8 104 104";

export function markColors(variant: "dark" | "light") {
  return variant === "dark"
    ? { wheel: "#F5A524", accent: "#FFFFFF" }
    : { wheel: "#1C1C1E", accent: "#B9770E" };
}

export function SarthiMark({
  variant = "dark",
  className,
  title = "Sarthi AI",
}: {
  variant?: "dark" | "light";
  className?: string;
  title?: string;
}) {
  const { wheel, accent } = markColors(variant);
  return (
    <svg
      viewBox={MARK_VIEWBOX}
      className={cn("shrink-0", className)}
      {...(title ? { role: "img", "aria-label": title } : { "aria-hidden": true })}
    >
      <circle cx="46" cy="60" r="36" fill="none" stroke={wheel} strokeWidth="6" />
      <g stroke={wheel} strokeWidth="5" strokeLinecap="round">
        {WHEEL_SPOKES.map(([x1, y1, x2, y2]) => (
          <line key={`${x1}-${y1}`} x1={x1} y1={y1} x2={x2} y2={y2} />
        ))}
      </g>
      <circle cx="46" cy="60" r="7" fill={accent} />
      {WAVE_PATHS.map((d) => (
        <path key={d} d={d} fill="none" stroke={accent} strokeWidth="6" strokeLinecap="round" />
      ))}
    </svg>
  );
}

/**
 * The mark with the name beside it, as in the brand's horizontal logo. `fullName` writes "Sarthi Voice AI", the name
 * our WhatsApp numbers show: Meta checks it against the public pages. The dashboards keep the shorter one.
 */
export function SarthiLogo({
  variant = "dark",
  className,
  fullName = false,
}: {
  variant?: "dark" | "light";
  className?: string;
  fullName?: boolean;
}) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <SarthiMark variant={variant} className="size-8" title="" />
      <span
        className={cn(
          "font-brand text-[22px] leading-none whitespace-nowrap font-extrabold tracking-[-0.03em]",
          variant === "dark" ? "text-white" : "text-charcoal"
        )}
      >
        Sarthi <span className="font-normal">{fullName ? "Voice AI" : "AI"}</span>
      </span>
    </span>
  );
}
