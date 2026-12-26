"use client";

import { motion, useReducedMotion, useScroll, useTransform } from "motion/react";
import { useRef } from "react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { Reveal, SectionLabel } from "@/components/landing/reveal";

/** The name's story (docs/brand/README.md): the charioteer who steers in the right direction. */
export function Story() {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "end start"] });
  const rotate = useTransform(scrollYProgress, [0, 1], [reduce ? 0 : -90, reduce ? 0 : 90]);

  return (
    <section ref={ref} id="story" className="relative isolate scroll-mt-16 overflow-hidden bg-charcoal py-28 text-white sm:py-36">
      <div aria-hidden="true" className="absolute top-1/2 -right-40 -z-10 -translate-y-1/2 opacity-[0.08] sm:-right-20 lg:right-0">
        <motion.div style={{ rotate }}>
          <SarthiMark variant="dark" className="size-[560px] sm:size-[640px]" title="" />
        </motion.div>
      </div>

      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <div className="max-w-3xl">
          <Reveal>
            <SectionLabel tone="dark">Why Sarthi</SectionLabel>
            <h2 className="mt-5 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-balance sm:text-6xl">
              In the Mahabharata, the <span className="text-saffron">sarthi</span> holds the reins.
            </h2>
          </Reveal>
          <Reveal delay={0.1}>
            <p className="mt-8 max-w-2xl font-brand text-lg leading-relaxed text-ink-soft sm:text-xl">
              Krishna was Arjuna&apos;s sarthi: the charioteer who steered the chariot in the right direction. Sarthi Voice AI
              plays that role for small businesses. It answers every customer call and takes the order today, and the
              data from those calls helps owners improve their day-to-day and grow.
            </p>
          </Reveal>
          <Reveal delay={0.2}>
            <p className="mt-12 font-brand text-2xl font-bold tracking-[-0.02em] sm:text-3xl">
              Your business, <span className="text-saffron">in the right direction.</span>
            </p>
          </Reveal>
        </div>
      </div>
    </section>
  );
}
