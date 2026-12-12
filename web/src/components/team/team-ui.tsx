"use client";

import { Check } from "lucide-react";
import Link from "next/link";

import { STEPS, type Progress, type Stage } from "@/lib/team-api";
import { cn } from "@/lib/utils";

// Shared pieces of the /team pages, in the brand's terms: ivory ground, white cards with a line border, charcoal
// primary buttons, saffron for the one thing to notice (kept to roughly a tenth of the screen).

export const STAGE_TONE: Record<Stage, string> = {
  changes_requested: "bg-red-50 text-red-800 ring-red-200",
  submitted: "bg-white text-ink ring-line",
  verified: "bg-white text-ink ring-line",
  nda_sent: "bg-saffron/15 text-accent-text ring-saffron/40",
  pos_pending: "bg-white text-ink ring-line",
  ready: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  live: "bg-charcoal text-white ring-charcoal",
};

export function StageChip({ p, className }: { p: Progress; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap ring-1",
        STAGE_TONE[p.stage],
        className
      )}
    >
      {p.stage === "live" && <span className="size-1.5 rounded-full bg-saffron" aria-hidden="true" />}
      {p.stage_label}
    </span>
  );
}

/** Details → Verified → Agreement → POS → Live, as five connected dots. */
export function ProgressTrack({ p, size = "sm" }: { p: Progress; size?: "sm" | "lg" }) {
  const steps = STEPS.filter((s) => s.key !== "pos" || p.checklist.pos !== "not_needed");
  const firstOpen = steps.findIndex((s) => !s.done(p));
  return (
    <ol className="flex w-full items-start" aria-label="Progress to live">
      {steps.map((s, i) => {
        const done = s.done(p);
        const current = i === firstOpen;
        return (
          <li key={s.key} className="flex min-w-0 flex-1 flex-col items-center gap-1.5 last:flex-none">
            <div className="flex w-full items-center">
              <span
                className={cn(
                  "flex shrink-0 items-center justify-center rounded-full",
                  size === "lg" ? "size-8" : "size-5",
                  done ? "bg-charcoal text-saffron" : current ? "bg-saffron text-charcoal ring-4 ring-saffron/25" : "bg-white ring-1 ring-line"
                )}
                aria-label={`${s.label}: ${done ? "done" : current ? "next" : "to do"}`}
              >
                {done && <Check className={size === "lg" ? "size-4" : "size-3"} strokeWidth={3} aria-hidden="true" />}
              </span>
              {i < steps.length - 1 && <span className={cn("h-0.5 flex-1", done ? "bg-charcoal" : "bg-line")} aria-hidden="true" />}
            </div>
            <span
              className={cn(
                "w-full truncate pr-2 text-[11px] font-medium",
                size === "lg" && "text-xs",
                done || current ? "text-ink" : "text-ink-muted"
              )}
            >
              {s.label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function Card({ title, action, children, className }: { title?: string; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-[14px] border border-line bg-white", className)}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <h2 className="text-sm font-bold">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export const inputClass =
  "h-12 w-full rounded-xl border border-line bg-white px-4 text-base text-ink outline-none transition-[border-color,box-shadow] placeholder:text-ink-muted/60 focus:border-saffron-deep focus:ring-4 focus:ring-saffron/20 aria-[invalid=true]:border-red-400";

export function Field({
  label,
  hint,
  error,
  htmlFor,
  optional,
  children,
}: {
  label: string;
  hint?: React.ReactNode;
  error?: string | null;
  htmlFor: string;
  optional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-sm font-semibold text-ink">
        {label}
        {optional && <span className="ml-1.5 font-normal text-ink-muted">optional</span>}
      </label>
      {children}
      {error ? (
        <p className="text-sm text-red-700" role="alert">
          {error}
        </p>
      ) : (
        hint && <p className="text-sm text-ink-muted">{hint}</p>
      )}
    </div>
  );
}

const BUTTON = {
  primary: "bg-charcoal text-white hover:bg-black",
  accent: "bg-saffron text-charcoal hover:bg-[#ffb43d]",
  outline: "border border-line bg-white text-ink hover:border-ink/30",
  danger: "border border-red-200 bg-white text-red-700 hover:bg-red-50",
};

export function buttonClass(kind: keyof typeof BUTTON = "primary", size: "md" | "lg" = "md") {
  return cn(
    "inline-flex cursor-pointer items-center justify-center gap-2 rounded-full font-semibold transition-[transform,background-color,border-color] active:scale-[0.98] focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:ring-offset-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50",
    size === "lg" ? "h-12 px-6 text-[15px]" : "h-10 px-4 text-sm",
    BUTTON[kind]
  );
}

export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="inline-flex items-center gap-1 text-sm font-medium text-ink-muted underline-offset-4 hover:text-ink hover:underline">
      ← {children}
    </Link>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error" | "success"; children: React.ReactNode }) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        "rounded-xl border px-4 py-3 text-sm",
        tone === "error" && "border-red-200 bg-red-50 text-red-800",
        tone === "success" && "border-emerald-200 bg-emerald-50 text-emerald-900",
        tone === "info" && "border-line bg-white text-ink"
      )}
    >
      {children}
    </p>
  );
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
}
