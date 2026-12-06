import { NotebookPen, PhoneMissed, Repeat } from "lucide-react";

import { Reveal, RevealGroup, RevealItem, SectionLabel } from "@/components/landing/reveal";

const CHIPS = [
  "Answers every call",
  "Hindi, English & Hinglish",
  "Knows your full menu",
  "Half, full, sizes & add-ons",
  "Reads the order back",
  "Orders on WhatsApp",
  "Petpooja integration (beta)",
  "Greets regulars by name",
  "Every call transcribed",
  "Follows your house rules",
];

/** A slow, endless strip of what Sarthi does, between the hero and the content. */
export function CapabilityMarquee() {
  return (
    <section aria-label="What Sarthi does" className="relative overflow-hidden border-b border-line bg-ivory py-5">
      <div className="pointer-events-none absolute inset-y-0 left-0 z-10 w-24 bg-gradient-to-r from-ivory to-transparent" />
      <div className="pointer-events-none absolute inset-y-0 right-0 z-10 w-24 bg-gradient-to-l from-ivory to-transparent" />
      <ul className="sarthi-marquee flex w-max gap-3">
        {[...CHIPS, ...CHIPS].map((chip, i) => (
          <li
            key={i}
            aria-hidden={i >= CHIPS.length}
            className="flex items-center gap-3 font-brand text-sm font-semibold whitespace-nowrap text-ink"
          >
            <span className="size-1.5 rounded-full bg-saffron-deep" />
            {chip}
          </li>
        ))}
      </ul>
    </section>
  );
}

const PAINS = [
  {
    icon: PhoneMissed,
    title: "Calls missed in the rush",
    body: "Friday, 8:30 pm. The kitchen is full and the phone keeps ringing. Every call nobody picks up is an order that went somewhere else.",
  },
  {
    icon: NotebookPen,
    title: "Orders on scraps of paper",
    body: "A wrong address, a forgotten raita, a size nobody wrote down. Then someone types it all into the POS again.",
  },
  {
    icon: Repeat,
    title: "The same questions, all day",
    body: "Are you open? Do you deliver to Kandivali? Is the paneer fresh? Each call takes a person away from the guests in front of them.",
  },
];

/** The owner's problem, in their words, before the product. */
export function Problem() {
  return (
    <section className="bg-ivory py-24 sm:py-32">
      <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
        <Reveal className="max-w-3xl">
          <SectionLabel>The rush-hour problem</SectionLabel>
          <h2 className="mt-4 font-brand text-4xl leading-[1.08] font-extrabold tracking-[-0.035em] text-ink text-balance sm:text-5xl">
            The phone rings when your hands are full.
          </h2>
          <p className="mt-5 max-w-2xl font-brand text-lg leading-relaxed text-ink-muted">
            Phone orders are some of your best customers. But they call at the busiest hour, and every call needs
            someone to stop what they are doing.
          </p>
        </Reveal>

        <RevealGroup className="mt-14 grid gap-4 md:grid-cols-3">
          {PAINS.map(({ icon: Icon, title, body }) => (
            <RevealItem
              key={title}
              className="group rounded-[14px] border border-line bg-white p-7 transition-[border-color,transform] duration-300 hover:-translate-y-1 hover:border-saffron-deep/40"
            >
              <span className="flex size-10 items-center justify-center rounded-[14px] bg-charcoal">
                <Icon className="size-5 text-saffron" strokeWidth={1.9} aria-hidden="true" />
              </span>
              <h3 className="mt-6 font-brand text-xl font-bold tracking-[-0.01em] text-ink">{title}</h3>
              <p className="mt-2 font-brand text-base leading-relaxed text-ink-muted">{body}</p>
            </RevealItem>
          ))}
        </RevealGroup>

        <Reveal className="mt-14">
          <p className="font-brand text-2xl leading-snug font-bold tracking-[-0.02em] text-ink sm:text-3xl">
            Sarthi picks up every call,{" "}
            <span className="text-saffron-deep">so your team can focus on serving guests.</span>
          </p>
        </Reveal>
      </div>
    </section>
  );
}
