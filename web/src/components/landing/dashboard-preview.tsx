"use client";

import {
  ArrowRight,
  BookOpenText,
  LayoutDashboard,
  Phone,
  PhoneIncoming,
  ReceiptText,
  ScrollText,
  Settings,
} from "lucide-react";
import { motion, useReducedMotion, useScroll, useTransform } from "motion/react";
import Link from "next/link";
import { useRef } from "react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { Reveal, SectionLabel } from "@/components/landing/reveal";
import { DASHBOARD_URL, SIGNUP_URL } from "@/lib/site";
import { cn } from "@/lib/utils";

const EASE_OUT = [0.22, 1, 0.36, 1] as const;

const NAV = [
  { icon: LayoutDashboard, label: "Overview", active: true },
  { icon: ReceiptText, label: "Orders" },
  { icon: Phone, label: "Calls" },
  { icon: BookOpenText, label: "Menu" },
  { icon: ScrollText, label: "House rules" },
  { icon: Settings, label: "Settings" },
];

const KPIS = [
  ["Calls answered", "48"],
  ["Orders taken", "31"],
  ["Order value", "₹18,420"],
  ["Calls missed", "0"],
];

const ORDERS = [
  ["#1042", "Chicken Dum Biryani (L), Raita, Paneer Tikka", "₹720", "New"],
  ["#1041", "Veg Hakka Noodles, Manchurian Gravy", "₹410", "Preparing"],
  ["#1040", "Mutton Biryani (Full) × 2, Butter Naan × 4", "₹1,360", "Out for delivery"],
  ["#1039", "Dal Makhani (Half), Jeera Rice", "₹330", "Delivered"],
];

const POINTS = [
  { icon: BookOpenText, title: "Edit your menu in seconds", body: "Change a price or mark a dish sold out. Sarthi uses the update on the next call." },
  { icon: Phone, title: "Every call and order in one place", body: "Read any call's transcript and see exactly what was ordered." },
  { icon: ScrollText, title: "Your rules, your way", body: "Delivery areas, timings and anything Sarthi should always say or never say." },
];

function StatusChip({ status }: { status: string }) {
  return (
    <span
      className={cn(
        "rounded-full px-2.5 py-1 font-brand text-[11px] font-semibold whitespace-nowrap",
        status === "New" && "bg-saffron text-charcoal",
        status === "Preparing" && "bg-charcoal text-white",
        status === "Out for delivery" && "bg-ivory text-ink ring-1 ring-line",
        status === "Delivered" && "text-ink-muted ring-1 ring-line"
      )}
    >
      {status}
    </span>
  );
}

/** A drawn (not screenshotted) owner dashboard that tilts upright as it scrolls into view. */
export function DashboardPreview() {
  const ref = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "center center"] });
  const rotateX = useTransform(scrollYProgress, [0, 1], [reduce ? 0 : 22, 0]);
  const scale = useTransform(scrollYProgress, [0, 1], [reduce ? 1 : 0.9, 1]);
  const y = useTransform(scrollYProgress, [0, 1], [reduce ? 0 : 60, 0]);

  return (
    <section id="dashboard" className="relative isolate scroll-mt-16 overflow-hidden bg-charcoal py-24 text-white sm:py-32">
      <div aria-hidden="true" className="sarthi-grid-bg absolute inset-0 -z-10" />
      <div
        aria-hidden="true"
        className="absolute top-1/2 left-1/2 -z-10 h-[520px] w-[900px] -translate-x-1/2 rounded-full bg-[radial-gradient(ellipse,rgb(245_165_36/0.16),transparent_65%)] blur-2xl"
      />

      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <Reveal className="mx-auto max-w-3xl text-center">
          <SectionLabel tone="dark">Your dashboard</SectionLabel>
          <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-balance sm:text-5xl">
            Every call, every order. One screen.
          </h2>
          <p className="mx-auto mt-5 max-w-2xl font-brand text-lg leading-relaxed text-ink-soft">
            See what came in while you were busy, update the menu from your phone, and tell Sarthi how your restaurant
            works.
          </p>
        </Reveal>

        <div ref={ref} className="mt-16 [perspective:1600px]">
          <motion.div
            style={{ rotateX, scale, y, transformOrigin: "50% 0%" }}
            className="overflow-hidden rounded-[20px] border border-charcoal-line bg-charcoal-raised p-2 shadow-[0_60px_140px_-40px_rgb(0_0_0/0.9)]"
          >
            <div className="flex items-center gap-2 px-3 py-2">
              <span className="flex gap-1.5" aria-hidden="true">
                <span className="size-2.5 rounded-full bg-white/15" />
                <span className="size-2.5 rounded-full bg-white/15" />
                <span className="size-2.5 rounded-full bg-white/15" />
              </span>
              <span className="mx-auto rounded-md bg-white/5 px-3 py-1 font-brand text-xs text-ink-soft">
                Sarthi · Owner dashboard
              </span>
            </div>

            <div className="grid overflow-hidden rounded-[14px] bg-ivory text-ink md:grid-cols-[210px_1fr]">
              <aside className="hidden flex-col gap-1 border-r border-line bg-white p-4 md:flex">
                <div className="mb-4 flex items-center gap-2.5 px-2">
                  <span className="flex size-8 items-center justify-center rounded-lg bg-charcoal">
                    <SarthiMark variant="dark" className="size-5" title="" />
                  </span>
                  <span className="font-brand text-sm leading-tight font-bold">Borivali Biryani Centre</span>
                </div>
                {NAV.map(({ icon: Icon, label, active }) => (
                  <span
                    key={label}
                    className={cn(
                      "flex items-center gap-2.5 rounded-lg px-3 py-2 font-brand text-sm font-medium",
                      active ? "bg-charcoal text-white" : "text-ink-muted"
                    )}
                  >
                    <Icon className={cn("size-4", active ? "text-saffron" : "")} aria-hidden="true" />
                    {label}
                  </span>
                ))}
              </aside>

              <div className="flex min-w-0 flex-col gap-5 p-4 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-brand text-xs font-bold tracking-[0.16em] text-accent-text uppercase">Tonight</p>
                    <p className="font-brand text-xl font-extrabold tracking-[-0.02em]">Good evening</p>
                  </div>
                  <motion.span
                    initial={{ opacity: 0, y: -8 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true }}
                    transition={{ delay: 0.8, duration: 0.5 }}
                    className="flex items-center gap-2 rounded-full bg-charcoal py-1.5 pr-3.5 pl-2 font-brand text-xs font-semibold text-white"
                  >
                    <span className="relative flex size-5 items-center justify-center rounded-full bg-saffron/20">
                      <span className="absolute inline-flex size-full animate-ping rounded-full bg-saffron/40 motion-reduce:animate-none" />
                      <PhoneIncoming className="relative size-3 text-saffron" aria-hidden="true" />
                    </span>
                    Sarthi is on a call
                  </motion.span>
                </div>

                <motion.ul
                  initial="hidden"
                  whileInView="show"
                  viewport={{ once: true, margin: "-80px" }}
                  variants={{ hidden: {}, show: { transition: { staggerChildren: 0.08 } } }}
                  className="grid grid-cols-2 gap-3 lg:grid-cols-4"
                >
                  {KPIS.map(([label, value]) => (
                    <motion.li
                      key={label}
                      variants={{ hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE_OUT } } }}
                      className="rounded-[14px] border border-line bg-white p-4"
                    >
                      <p className="font-brand text-xs text-ink-muted">{label}</p>
                      <p className="mt-1 font-brand text-2xl font-extrabold tracking-[-0.02em] tabular-nums">{value}</p>
                    </motion.li>
                  ))}
                </motion.ul>

                <div className="overflow-hidden rounded-[14px] border border-line bg-white">
                  <div className="flex items-center justify-between border-b border-line px-4 py-3">
                    <p className="font-brand text-sm font-bold">Phone orders</p>
                    <p className="font-brand text-xs text-ink-muted">Live</p>
                  </div>
                  <motion.ul
                    initial="hidden"
                    whileInView="show"
                    viewport={{ once: true, margin: "-60px" }}
                    variants={{ hidden: {}, show: { transition: { staggerChildren: 0.1, delayChildren: 0.3 } } }}
                    className="divide-y divide-line"
                  >
                    {ORDERS.map(([id, items, total, status]) => (
                      <motion.li
                        key={id}
                        variants={{ hidden: { opacity: 0, x: -16 }, show: { opacity: 1, x: 0, transition: { duration: 0.5, ease: EASE_OUT } } }}
                        className="flex items-center gap-3 px-4 py-3"
                      >
                        <span className="w-12 shrink-0 font-brand text-xs font-bold text-ink-muted tabular-nums">{id}</span>
                        <span className="min-w-0 flex-1 truncate font-brand text-sm text-ink">{items}</span>
                        <span className="hidden font-brand text-sm font-semibold tabular-nums sm:block">{total}</span>
                        <StatusChip status={status} />
                      </motion.li>
                    ))}
                  </motion.ul>
                </div>
              </div>
            </div>
          </motion.div>
        </div>

        <div className="mt-16 grid gap-8 md:grid-cols-3">
          {POINTS.map(({ icon: Icon, title, body }, i) => (
            <Reveal key={title} delay={i * 0.1} className="flex gap-4">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-[14px] bg-white/5 ring-1 ring-charcoal-line">
                <Icon className="size-5 text-saffron" strokeWidth={1.9} aria-hidden="true" />
              </span>
              <div>
                <h3 className="font-brand text-lg font-bold">{title}</h3>
                <p className="mt-1 font-brand text-base leading-relaxed text-ink-soft">{body}</p>
              </div>
            </Reveal>
          ))}
        </div>

        <Reveal className="mt-14 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <Link
            href={SIGNUP_URL}
            className="inline-flex h-12 items-center gap-2 rounded-full bg-saffron px-6 font-brand text-sm font-semibold text-charcoal transition-[transform,background-color] hover:bg-[#ffb43d] active:scale-[0.97] focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal focus-visible:outline-none"
          >
            Create your account <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
          <Link
            href={DASHBOARD_URL}
            className="inline-flex h-12 items-center rounded-full border border-white/15 px-6 font-brand text-sm font-semibold text-white transition-colors hover:bg-white/5 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
          >
            Open your dashboard
          </Link>
        </Reveal>
      </div>
    </section>
  );
}
