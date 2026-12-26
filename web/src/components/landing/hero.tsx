"use client";

import { ArrowRight, Check } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { useIntroDone } from "@/components/landing/intro";
import { LiveCall } from "@/components/landing/live-call";
import { FOUNDER, SIGNUP_URL } from "@/lib/site";

const EASE_OUT = [0.22, 1, 0.36, 1] as const;

const rise = {
  hidden: { opacity: 0, y: 28, filter: "blur(8px)" },
  show: { opacity: 1, y: 0, filter: "blur(0px)", transition: { duration: 0.8, ease: EASE_OUT } },
};

const TRUST = ["14-day free trial", "Hindi & English", "Petpooja integration"];

/** The charcoal hero band: the promise on the left, a live call being answered on the right. */
export function Hero() {
  const ready = useIntroDone();

  return (
    <section className="relative isolate overflow-hidden bg-charcoal pt-28 pb-24 text-white sm:pt-36 sm:pb-32">
      <div aria-hidden="true" className="sarthi-grid-bg absolute inset-0 -z-10" />
      <div
        aria-hidden="true"
        className="absolute -bottom-64 -left-64 -z-10 opacity-[0.05]"
      >
        <SarthiMark variant="dark" className="sarthi-spin-slow size-[720px]" title="" />
      </div>

      <div className="mx-auto grid w-full max-w-6xl grid-cols-[minmax(0,1fr)] items-center gap-16 px-4 sm:px-6 lg:grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] lg:gap-10">
        <motion.div
          initial="hidden"
          animate={ready ? "show" : "hidden"}
          variants={{ hidden: {}, show: { transition: { staggerChildren: 0.1, delayChildren: 0.1 } } }}
          className="flex flex-col items-start"
        >
          <motion.p
            variants={rise}
            className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 py-1.5 pr-3.5 pl-2 font-brand text-xs font-semibold tracking-[0.14em] text-ink-soft uppercase"
          >
            <span className="flex size-5 items-center justify-center rounded-full bg-saffron/15">
              <span className="size-1.5 rounded-full bg-saffron" />
            </span>
            AI voice agents for MSMEs
          </motion.p>

          <h1 className="mt-6 font-brand text-[44px] leading-[1.02] font-extrabold tracking-[-0.04em] text-balance sm:text-6xl lg:text-[76px]">
            <motion.span variants={rise} className="block">
              Zero missed
            </motion.span>{" "}
            <motion.span variants={rise} className="relative inline-block text-saffron">
              orders.
              <motion.svg
                aria-hidden="true"
                viewBox="0 0 300 24"
                className="absolute -bottom-3 left-0 h-4 w-full"
                preserveAspectRatio="none"
              >
                <motion.path
                  d="M4 16 C 60 4, 120 4, 160 12 S 260 22, 296 8"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="5"
                  strokeLinecap="round"
                  initial={{ pathLength: 0, opacity: 0 }}
                  animate={ready ? { pathLength: 1, opacity: 0.55 } : { pathLength: 0, opacity: 0 }}
                  transition={{ delay: 0.9, duration: 0.9, ease: EASE_OUT }}
                />
              </motion.svg>
            </motion.span>{" "}
            <motion.span
              variants={rise}
              className="mt-8 block max-w-xl text-2xl leading-snug font-bold tracking-[-0.02em] sm:text-3xl"
            >
              Every call answered in your customer’s language.
            </motion.span>
          </h1>

          <motion.p variants={rise} className="mt-5 max-w-xl font-brand text-lg leading-relaxed text-ink-soft">
            Sarthi Voice AI is the phone agent for restaurants, cafés and pharmacies. It picks up every call, takes the order
            the way your best staff would, and sends it to you on WhatsApp.
          </motion.p>

          <motion.div variants={rise} className="mt-9 flex w-full flex-col gap-3 sm:w-auto sm:flex-row">
            <Link
              href={SIGNUP_URL}
              className="group inline-flex h-13 items-center justify-center gap-2 rounded-full bg-saffron px-7 font-brand text-base font-semibold text-charcoal shadow-[0_10px_40px_-10px_rgb(245_165_36/0.7)] transition-[transform,background-color,box-shadow] hover:bg-[#ffb43d] hover:shadow-[0_14px_50px_-10px_rgb(245_165_36/0.85)] active:scale-[0.97] focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal focus-visible:outline-none"
            >
              Start free trial
              <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            </Link>
            <a
              href={FOUNDER.whatsapp}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-13 items-center justify-center rounded-full border border-white/15 px-7 font-brand text-base font-semibold text-white transition-colors hover:border-white/30 hover:bg-white/5 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
            >
              Book a live demo
            </a>
          </motion.div>

          <motion.ul variants={rise} className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
            {TRUST.map((item) => (
              <li key={item} className="flex items-center gap-2 font-brand text-sm text-ink-soft">
                <Check className="size-4 text-saffron" aria-hidden="true" />
                {item}
              </li>
            ))}
          </motion.ul>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 40, scale: 0.96 }}
          animate={ready ? { opacity: 1, y: 0, scale: 1 } : { opacity: 0, y: 40, scale: 0.96 }}
          transition={{ duration: 1, delay: 0.35, ease: EASE_OUT }}
          className="sm:pb-12"
        >
          <LiveCall />
        </motion.div>
      </div>
    </section>
  );
}
