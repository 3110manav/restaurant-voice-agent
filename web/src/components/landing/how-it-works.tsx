"use client";

import { MessageSquareText, PhoneIncoming, ReceiptText } from "lucide-react";
import { motion, useScroll, useSpring } from "motion/react";
import { useRef } from "react";

import { Reveal, RevealGroup, RevealItem, SectionLabel } from "@/components/landing/reveal";

const STEPS = [
  {
    icon: PhoneIncoming,
    title: "A customer calls your number",
    body: "Sarthi answers on the first ring, even at peak hour, in Hindi, English or a mix of both.",
  },
  {
    icon: MessageSquareText,
    title: "Sarthi takes the order",
    body: "It knows your menu, sizes and add-ons, suggests what goes well together, and reads the order back before placing it.",
  },
  {
    icon: ReceiptText,
    title: "You get it on WhatsApp",
    body: "The order, total and address land on your WhatsApp, and straight in Petpooja, ready for the kitchen.",
  },
];

/** Three steps on a line that fills in as the section scrolls past. */
export function HowItWorks() {
  const ref = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 75%", "end 55%"] });
  const progress = useSpring(scrollYProgress, { stiffness: 120, damping: 30, mass: 0.4 });

  return (
    <section id="how-it-works" className="scroll-mt-16 border-t border-line bg-white py-24 sm:py-32">
      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <Reveal className="mx-auto max-w-2xl text-center">
          <SectionLabel>How it works</SectionLabel>
          <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-ink text-balance sm:text-5xl">
            From ring to kitchen, without lifting the phone.
          </h2>
        </Reveal>

        <div ref={ref} className="relative mt-16 sm:mt-20">
          {/* The track: across on wide screens, down on phones. */}
          <div aria-hidden="true" className="absolute top-6 right-[16.66%] left-[16.66%] hidden h-px bg-line md:block">
            <motion.div className="h-full origin-left bg-saffron-deep" style={{ scaleX: progress }} />
          </div>
          <div aria-hidden="true" className="absolute top-6 bottom-6 left-6 w-px bg-line md:hidden">
            <motion.div className="h-full w-full origin-top bg-saffron-deep" style={{ scaleY: progress }} />
          </div>

          <RevealGroup as="ol" stagger={0.15} className="relative grid gap-12 md:grid-cols-3 md:gap-8">
            {STEPS.map(({ icon: Icon, title, body }, i) => (
              <RevealItem
                as="li"
                key={title}
                className="flex gap-5 md:flex-col md:items-center md:text-center"
              >
                <span className="relative z-10 flex size-12 shrink-0 items-center justify-center rounded-[14px] bg-charcoal ring-8 ring-white">
                  <Icon className="size-5 text-saffron" strokeWidth={1.9} aria-hidden="true" />
                </span>
                <div>
                  <p className="font-brand text-xs font-bold tracking-[0.18em] text-accent-text">0{i + 1}</p>
                  <h3 className="mt-2 font-brand text-xl font-bold tracking-[-0.01em] text-ink">{title}</h3>
                  <p className="mt-2 font-brand text-base leading-relaxed text-ink-muted md:mx-auto md:max-w-xs">
                    {body}
                  </p>
                </div>
              </RevealItem>
            ))}
          </RevealGroup>
        </div>
      </div>
    </section>
  );
}
