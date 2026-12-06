"use client";

import { ArrowRight, BookOpenText, Check, Languages, Phone, Plug, ScrollText, Search, UserRound } from "lucide-react";
import { motion } from "motion/react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { Reveal, RevealGroup, RevealItem, SectionLabel } from "@/components/landing/reveal";
import { cn } from "@/lib/utils";

const EASE_OUT = [0.22, 1, 0.36, 1] as const;

function Card({
  icon: Icon,
  title,
  body,
  className,
  children,
}: {
  icon: React.ComponentType<{ className?: string; strokeWidth?: number; "aria-hidden"?: boolean }>;
  title: string;
  body: string;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <RevealItem
      className={cn(
        "group relative flex flex-col overflow-hidden rounded-[14px] border border-line bg-white p-7 transition-[border-color,box-shadow] duration-300 hover:border-saffron-deep/40 hover:shadow-[0_20px_50px_-30px_rgb(28_28_30/0.25)]",
        className
      )}
    >
      <span className="flex size-10 items-center justify-center rounded-[14px] bg-charcoal">
        <Icon className="size-5 text-saffron" strokeWidth={1.9} aria-hidden />
      </span>
      <h3 className="mt-6 font-brand text-xl font-bold tracking-[-0.01em] text-ink">{title}</h3>
      <p className="mt-2 max-w-md font-brand text-base leading-relaxed text-ink-muted">{body}</p>
      {children && <div className="mt-7 flex flex-1 flex-col justify-end">{children}</div>}
    </RevealItem>
  );
}

const inView = { initial: "hidden", whileInView: "show", viewport: { once: true, margin: "-60px" } } as const;

function MenuSearch() {
  const results = [
    ["Paneer Butter Masala", "Half ₹220 · Full ₹320"],
    ["Dal Makhani", "Half ₹180 · Full ₹260"],
    ["Malai Kofta", "Full ₹300"],
  ];
  return (
    <motion.div {...inView} variants={{ hidden: {}, show: { transition: { staggerChildren: 0.12, delayChildren: 0.3 } } }} className="rounded-[14px] border border-line bg-ivory p-4">
      <div className="flex items-center gap-2 rounded-full border border-line bg-white px-4 py-2.5">
        <Search className="size-4 text-ink-muted" aria-hidden="true" />
        <span className="font-brand text-sm text-ink">&ldquo;Kuch creamy sa, kam spicy&rdquo;</span>
      </div>
      <ul className="mt-3 grid gap-2">
        {results.map(([name, price]) => (
          <motion.li
            key={name}
            variants={{ hidden: { opacity: 0, x: -12 }, show: { opacity: 1, x: 0, transition: { duration: 0.5, ease: EASE_OUT } } }}
            className="flex items-center justify-between gap-3 rounded-xl bg-white px-4 py-2.5"
          >
            <span className="flex items-center gap-2 font-brand text-sm font-semibold text-ink">
              <span className="flex size-3.5 items-center justify-center rounded-[3px] border border-[#2f7a3b]">
                <span className="size-1.5 rounded-full bg-[#2f7a3b]" />
              </span>
              {name}
            </span>
            <span className="font-brand text-xs text-ink-muted tabular-nums">{price}</span>
          </motion.li>
        ))}
      </ul>
    </motion.div>
  );
}

function LanguageBubbles() {
  const lines = ["Do butter naan dena", "दो बटर नान भेज दो", "Two butter naan, please"];
  return (
    <motion.div {...inView} variants={{ hidden: {}, show: { transition: { staggerChildren: 0.15, delayChildren: 0.2 } } }} className="flex flex-col gap-2">
      {lines.map((line) => (
        <motion.span
          key={line}
          variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE_OUT } } }}
          className="w-fit rounded-2xl rounded-bl-md bg-ivory px-3.5 py-2 font-brand text-sm text-ink"
        >
          {line}
        </motion.span>
      ))}
      <motion.span
        variants={{ hidden: { opacity: 0, scale: 0.9 }, show: { opacity: 1, scale: 1, transition: { duration: 0.4 } } }}
        className="mt-1 inline-flex w-fit items-center gap-2 self-end rounded-full bg-charcoal px-3 py-1.5 font-brand text-xs font-semibold text-white"
      >
        <Check className="size-3.5 text-saffron" aria-hidden="true" /> 2 × Butter Naan
      </motion.span>
    </motion.div>
  );
}

function PosLink() {
  return (
    <div className="flex items-center gap-3">
      <span className="flex size-12 items-center justify-center rounded-[14px] bg-charcoal">
        <SarthiMark variant="dark" className="size-7" title="" />
      </span>
      <div className="relative h-px flex-1 overflow-hidden bg-line">
        <motion.span
          className="absolute inset-y-0 w-10 bg-gradient-to-r from-transparent via-saffron-deep to-transparent"
          animate={{ x: ["-40px", "220px"] }}
          transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }}
        />
      </div>
      <span className="flex h-12 items-center rounded-[14px] border border-line bg-ivory px-4 font-brand text-sm font-bold text-ink">
        Petpooja
      </span>
    </div>
  );
}

function CallLog() {
  const calls = [
    ["+91 98•••• 4210", "2:14", "Order · ₹720"],
    ["+91 99•••• 0871", "0:48", "Asked about timings"],
    ["+91 90•••• 3356", "1:52", "Order · ₹410"],
  ];
  return (
    <motion.ul {...inView} variants={{ hidden: {}, show: { transition: { staggerChildren: 0.1, delayChildren: 0.2 } } }} className="divide-y divide-line rounded-[14px] border border-line bg-ivory">
      {calls.map(([number, length, outcome]) => (
        <motion.li
          key={number}
          variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE_OUT } } }}
          className="flex items-center gap-3 px-4 py-3"
        >
          <span className="flex size-8 items-center justify-center rounded-full bg-white ring-1 ring-line">
            <Phone className="size-3.5 text-saffron-deep" aria-hidden="true" />
          </span>
          <span className="flex-1 font-brand text-sm font-medium text-ink tabular-nums">{number}</span>
          <span className="hidden font-brand text-xs text-ink-muted tabular-nums sm:block">{length}</span>
          <span className="rounded-full bg-white px-2.5 py-1 font-brand text-xs font-semibold text-ink ring-1 ring-line">{outcome}</span>
          <span className="hidden items-center gap-1 font-brand text-xs font-semibold text-accent-text sm:flex">
            Transcript <ArrowRight className="size-3" aria-hidden="true" />
          </span>
        </motion.li>
      ))}
    </motion.ul>
  );
}

/** What Sarthi does on every call, as a bento grid with a small live visual in the bigger cells. */
export function Features() {
  return (
    <section id="features" className="scroll-mt-16 border-t border-line bg-ivory py-24 sm:py-32">
      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <Reveal className="max-w-3xl">
          <SectionLabel>Features</SectionLabel>
          <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-ink text-balance sm:text-5xl">
            Like your best staff on the phone. On every call.
          </h2>
          <p className="mt-5 max-w-2xl font-brand text-lg leading-relaxed text-ink-muted">
            Sarthi learns your menu and your rules, talks the way your customers talk, and puts every order where you
            already work.
          </p>
        </Reveal>

        <RevealGroup className="mt-14 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          <Card
            icon={BookOpenText}
            title="Knows your whole menu"
            body="Half or full, sizes and add-ons. Callers can describe what they feel like, and Sarthi suggests the right raita or naan to go with it."
            className="md:col-span-2"
          >
            <MenuSearch />
          </Card>
          <Card
            icon={Languages}
            title="Speaks like your customers"
            body="Hindi, English, or the mix of both most callers use. Sarthi follows the caller's language."
          >
            <LanguageBubbles />
          </Card>
          <Card
            icon={Plug}
            title="Petpooja integration (beta)"
            body="Orders can go straight into your Petpooja POS, so nobody types them in twice."
          >
            <PosLink />
          </Card>
          <Card
            icon={UserRound}
            title="Remembers your regulars"
            body="A returning caller is greeted by name and offered their last address, so repeat orders take seconds."
          >
            <p className="w-fit rounded-2xl rounded-bl-md bg-charcoal px-3.5 py-2.5 font-brand text-sm text-white">
              Welcome back, Priya! Same address near Shanti Nagar?
            </p>
          </Card>
          <Card
            icon={ScrollText}
            title="Follows your house rules"
            body="Delivery areas, timings, what's off today. Write them once in your dashboard and Sarthi follows them on every call."
          >
            <ul className="flex flex-col gap-2">
              {["Delivery within 5 km", "Kitchen closes at 11:30 pm", "Minimum order ₹300"].map((rule) => (
                <li key={rule} className="flex items-center gap-2 font-brand text-sm text-ink">
                  <Check className="size-4 text-saffron-deep" aria-hidden="true" /> {rule}
                </li>
              ))}
            </ul>
          </Card>
          <Card
            icon={Phone}
            title="Every call, on record"
            body="See every call in your dashboard with its transcript and what was ordered, so you know what customers ask for."
            className="md:col-span-2 lg:col-span-3"
          >
            <CallLog />
          </Card>
        </RevealGroup>
      </div>
    </section>
  );
}
