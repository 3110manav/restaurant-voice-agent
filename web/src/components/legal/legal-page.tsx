import Link from "next/link";
import type { ReactNode } from "react";

import { SarthiLogo } from "@/components/brand/sarthi-mark";
import { LandingFooter } from "@/components/landing/footer";
import { CONTACTS, CONTACT_EMAIL } from "@/lib/site";

/** One numbered section of a legal page: a heading, then paragraphs and lists as children. */
export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-10">
      <h2 className="font-brand text-xl font-bold tracking-tight text-charcoal">{title}</h2>
      <div className="mt-3 flex flex-col gap-3 font-brand text-[15px] leading-relaxed text-ink">{children}</div>
    </section>
  );
}

export function LegalList({ items }: { items: ReactNode[] }) {
  return (
    <ul className="list-disc space-y-2 pl-5 marker:text-saffron-deep">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  );
}

/** How to reach us, shown at the end of both pages. The details are the ones on the landing page. */
export function LegalContact() {
  return (
    <LegalSection title="Contact us">
      <p>For any question about this page, or to use any of the rights above, email, call or message Sarthi Voice AI:</p>
      <ul className="space-y-1">
        <li>
          <span className="font-semibold">Email</span>:{" "}
          <a href={`mailto:${CONTACT_EMAIL}`} className="underline decoration-saffron-deep underline-offset-2">
            {CONTACT_EMAIL}
          </a>
        </li>
        {CONTACTS.map((c) => (
          <li key={c.tel}>
            <span className="font-semibold">{c.name}</span>:{" "}
            <a href={c.tel} className="underline decoration-saffron-deep underline-offset-2 tabular-nums">
              {c.phoneDisplay}
            </a>
          </li>
        ))}
      </ul>
    </LegalSection>
  );
}

/** The shared frame of the Privacy Policy and the Terms: the brand's ivory ground, a slim top bar, the landing footer. */
export function LegalPage({
  title,
  updated,
  intro,
  children,
}: {
  title: string;
  updated: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-1 flex-col bg-ivory font-brand text-ink selection:bg-saffron selection:text-charcoal">
      <header className="border-b border-black/10">
        <div className="mx-auto flex w-full max-w-3xl items-center justify-between px-4 py-4 sm:px-6">
          <Link href="/" aria-label="Sarthi Voice AI home" className="rounded-sm focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
            <SarthiLogo variant="light" fullName />
          </Link>
          <nav aria-label="Legal" className="flex gap-5 text-sm">
            <Link href="/privacy" className="underline-offset-4 hover:underline">
              Privacy
            </Link>
            <Link href="/terms" className="underline-offset-4 hover:underline">
              Terms
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12 sm:px-6">
        <h1 className="font-brand text-3xl font-bold tracking-tight text-charcoal sm:text-4xl">{title}</h1>
        <p className="mt-2 text-sm text-ink-soft">Last updated {updated}</p>
        <p className="mt-6 font-brand text-[15px] leading-relaxed text-ink">{intro}</p>
        {children}
      </main>
      <LandingFooter />
    </div>
  );
}
