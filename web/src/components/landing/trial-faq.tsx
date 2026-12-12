"use client";

import { ArrowRight, ChevronDown, Phone } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { Reveal, SectionLabel } from "@/components/landing/reveal";
import { FAQS } from "@/lib/faqs";
import { CONTACTS, SIGNUP_URL } from "@/lib/site";
import { cn } from "@/lib/utils";

/** The saffron "14-day free trial" band, as the brand's leaflets have it. */
export function TrialBand() {
  return (
    <section className="relative isolate overflow-hidden bg-saffron py-20 text-charcoal sm:py-24">
      <svg aria-hidden="true" viewBox="0 0 400 400" className="absolute top-1/2 -right-24 -z-10 size-[520px] -translate-y-1/2 opacity-25">
        {[60, 100, 140, 180].map((r) => (
          <path
            key={r}
            d={`M ${200 + r * 0.55} ${200 - r * 0.83} A ${r} ${r} 0 0 1 ${200 + r * 0.55} ${200 + r * 0.83}`}
            fill="none"
            stroke="#1C1C1E"
            strokeWidth="10"
            strokeLinecap="round"
          />
        ))}
      </svg>
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
        <Reveal className="max-w-2xl">
          <p className="font-brand text-xs font-bold tracking-[0.18em] uppercase">14-day free trial</p>
          <h2 className="mt-4 font-brand text-4xl leading-[1.05] font-extrabold tracking-[-0.035em] text-balance sm:text-5xl">
            We&apos;re offering a 14-day free trial.
          </h2>
          <p className="mt-4 max-w-xl font-brand text-lg leading-relaxed text-charcoal/80">
            We set Sarthi up with your menu, you try it on real calls, and decide after.
          </p>
        </Reveal>
        <Reveal delay={0.1} className="flex w-full shrink-0 flex-col gap-3 sm:w-auto lg:min-w-[340px]">
          <Link
            href={SIGNUP_URL}
            className="inline-flex h-13 items-center justify-center gap-2 rounded-full bg-charcoal px-7 font-brand text-base font-semibold whitespace-nowrap text-white transition-[transform,background-color] hover:bg-black active:scale-[0.97] focus-visible:ring-2 focus-visible:ring-charcoal focus-visible:ring-offset-2 focus-visible:ring-offset-saffron focus-visible:outline-none"
          >
            Start free trial <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
          <p className="mt-2 font-brand text-xs font-bold tracking-[0.18em] uppercase">Or call us for a live demo</p>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-1">
            {CONTACTS.map((c) => (
              <li key={c.tel}>
                <a
                  href={c.tel}
                  className="flex items-center gap-3 rounded-[14px] border-2 border-charcoal/80 px-4 py-3 transition-colors hover:bg-charcoal/5 focus-visible:ring-2 focus-visible:ring-charcoal focus-visible:outline-none"
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-charcoal">
                    <Phone className="size-4 text-saffron" aria-hidden="true" />
                  </span>
                  <span>
                    <span className="block font-brand text-sm font-bold">{c.name}</span>
                    <span className="block font-brand text-sm tabular-nums">{c.phoneDisplay}</span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </Reveal>
      </div>
    </section>
  );
}

function FaqItem({ q, a }: { q: string; a: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <li className="border-b border-line">
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((v) => !v)}
          className="flex w-full cursor-pointer items-center justify-between gap-6 py-6 text-left font-brand text-lg font-semibold text-ink focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none"
        >
          {q}
          <span
            className={cn(
              "flex size-8 shrink-0 items-center justify-center rounded-full border border-line transition-[transform,background-color] duration-300",
              open && "rotate-180 bg-charcoal"
            )}
          >
            <ChevronDown className={cn("size-4", open ? "text-saffron" : "text-ink-muted")} aria-hidden="true" />
          </span>
        </button>
      </h3>
      <div
        id={id}
        className={cn(
          "grid transition-[grid-template-rows,opacity] duration-300 ease-out",
          open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
        )}
      >
        <div className="overflow-hidden">
          <p className="max-w-2xl pb-6 font-brand text-base leading-relaxed text-ink-muted">{a}</p>
        </div>
      </div>
    </li>
  );
}

export function Faq() {
  return (
    <section id="faq" className="scroll-mt-16 bg-ivory py-24 sm:py-32">
      <div className="mx-auto grid w-full max-w-6xl gap-12 px-4 sm:px-6 lg:grid-cols-[1fr_1.6fr]">
        <Reveal>
          <SectionLabel>FAQ</SectionLabel>
          <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-ink sm:text-5xl">
            Questions owners ask.
          </h2>
          <p className="mt-5 font-brand text-lg leading-relaxed text-ink-muted">
            Something else on your mind?{" "}
            Call{" "}
            {CONTACTS.map((c, i) => (
              <span key={c.tel}>
                {i > 0 && " or "}
                <a href={c.tel} className="font-semibold text-accent-text underline-offset-4 hover:underline">
                  {c.firstName}
                </a>
              </span>
            ))}
            .
          </p>
        </Reveal>
        <Reveal delay={0.1}>
          <ul className="border-t border-line">
            {FAQS.map((f) => (
              <FaqItem key={f.q} {...f} />
            ))}
          </ul>
        </Reveal>
      </div>
    </section>
  );
}
