"use client";

import { Check, Coffee, Pill, UtensilsCrossed } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";

import { Reveal, SectionLabel } from "@/components/landing/reveal";
import { cn } from "@/lib/utils";

const VERTICALS = [
  {
    id: "restaurants",
    icon: UtensilsCrossed,
    label: "Restaurants",
    title: "Biryani, thali, Chinese or pizza.",
    body: "Sarthi knows half and full, sizes and add-ons, suggests what goes well together, and reads the order back before it reaches your kitchen.",
    points: ["Sizes, half / full and add-ons", "Suggests the right sides", "Delivery address or pickup"],
    quote: "Ek shahi paneer, aur do butter naan.",
  },
  {
    id: "cafes",
    icon: Coffee,
    label: "Cafés",
    title: "Your regulars' usual, without the queue.",
    body: "Sarthi takes the size and every customisation, confirms the pickup or delivery, and sends the order over while your team stays at the counter.",
    points: ["Sizes and customisations", "Pickup or delivery", "Your menu, your prices"],
    quote: "One large cold coffee, less sugar, for pickup.",
  },
  {
    id: "pharmacies",
    icon: Pill,
    label: "Pharmacies",
    title: "The right medicine, with the pharmacist in charge.",
    body: "Callers can ask for a medicine by name or describe what they need. Sarthi finds it, flags anything that needs a prescription, and never gives doses or diagnoses.",
    points: ["Finds medicines by name or need", "Flags prescription medicines", "Your pharmacist confirms every order"],
    quote: "Dolo 650 ka ek strip aur ORS bhej dijiye.",
  },
];

/** Who Sarthi is for, as tabs. */
export function Verticals() {
  const [active, setActive] = useState(VERTICALS[0].id);
  const current = VERTICALS.find((v) => v.id === active) ?? VERTICALS[0];

  return (
    <section className="border-t border-line bg-white py-24 sm:py-32">
      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <Reveal className="flex flex-col gap-8 md:flex-row md:items-end md:justify-between">
          <div className="max-w-2xl">
            <SectionLabel>Built for</SectionLabel>
            <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-ink text-balance sm:text-5xl">
              For every business that takes orders by phone.
            </h2>
          </div>
          <div role="tablist" aria-label="Business type" className="flex w-full gap-1 rounded-full border border-line bg-ivory p-1 sm:w-fit">
            {VERTICALS.map((v) => (
              <button
                key={v.id}
                type="button"
                role="tab"
                id={`tab-${v.id}`}
                aria-selected={v.id === active}
                aria-controls={`panel-${v.id}`}
                onClick={() => setActive(v.id)}
                className={cn(
                  "relative flex h-11 flex-1 cursor-pointer items-center justify-center gap-2 rounded-full px-3 font-brand text-sm font-semibold transition-colors sm:flex-none sm:px-4 focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none",
                  v.id === active ? "text-white" : "text-ink-muted hover:text-ink"
                )}
              >
                {v.id === active && (
                  <motion.span layoutId="vertical-pill" className="absolute inset-0 rounded-full bg-charcoal" transition={{ type: "spring", stiffness: 400, damping: 34 }} />
                )}
                <v.icon className={cn("relative hidden size-4 sm:block", v.id === active && "text-saffron")} aria-hidden="true" />
                <span className="relative">{v.label}</span>
              </button>
            ))}
          </div>
        </Reveal>

        <div className="mt-12 overflow-hidden rounded-[28px] border border-line bg-ivory">
          <AnimatePresence mode="wait">
            <motion.div
              key={current.id}
              role="tabpanel"
              id={`panel-${current.id}`}
              aria-labelledby={`tab-${current.id}`}
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
              className="grid gap-10 p-7 sm:p-10 md:grid-cols-[1.2fr_1fr] md:items-center lg:p-14"
            >
              <div>
                <h3 className="font-brand text-3xl leading-tight font-extrabold tracking-[-0.03em] text-ink">{current.title}</h3>
                <p className="mt-4 max-w-xl font-brand text-lg leading-relaxed text-ink-muted">{current.body}</p>
                <ul className="mt-7 flex flex-col gap-3">
                  {current.points.map((p) => (
                    <li key={p} className="flex items-center gap-3 font-brand text-base font-medium text-ink">
                      <span className="flex size-6 items-center justify-center rounded-full bg-charcoal">
                        <Check className="size-3.5 text-saffron" aria-hidden="true" />
                      </span>
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="relative flex items-center justify-center">
                <div className="w-full max-w-sm rounded-[20px] bg-charcoal p-6 text-white shadow-[0_30px_80px_-30px_rgb(28_28_30/0.6)]">
                  <p className="font-brand text-[11px] font-bold tracking-[0.16em] text-saffron uppercase">On the phone</p>
                  <p className="mt-3 font-brand text-xl leading-snug font-semibold">&ldquo;{current.quote}&rdquo;</p>
                  <div className="mt-6 flex h-8 items-center gap-[3px]" aria-hidden="true">
                    {Array.from({ length: 28 }).map((_, i) => (
                      <motion.span
                        key={i}
                        className="h-full w-[3px] origin-center rounded-full bg-saffron/80"
                        animate={{ scaleY: [0.2, 0.3 + ((i * 29) % 10) / 14, 0.2] }}
                        transition={{ duration: 1 + ((i * 7) % 5) / 10, repeat: Infinity, ease: "easeInOut" }}
                      />
                    ))}
                  </div>
                </div>
              </div>
            </motion.div>
          </AnimatePresence>
        </div>
        <p className="mt-6 font-brand text-sm text-ink-muted">
          Sarthi is built to work for any MSME that takes orders or enquiries by phone.
        </p>
      </div>
    </section>
  );
}
