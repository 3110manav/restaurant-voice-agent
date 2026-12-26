import { ArrowUpRight } from "lucide-react";
import Link from "next/link";

import { SarthiLogo } from "@/components/brand/sarthi-mark";
import { DEMO_STORES } from "@/lib/demo";
import { CONTACTS, CONTACT_EMAIL, DASHBOARD_URL, FOUNDER, NAV_LINKS, SIGNUP_URL } from "@/lib/site";

const linkClass =
  "rounded-sm font-brand text-sm text-ink-soft transition-colors hover:text-white focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none";

function demoHref(slug: string, table?: string) {
  return table ? `/r/${slug}?table=${table}` : `/r/${slug}`;
}

/** The charcoal footer. The three demo stores live here, under "See it live", one click from their menu. */
export function LandingFooter() {
  return (
    <footer className="bg-charcoal text-white">
      <div className="mx-auto w-full max-w-6xl px-4 pt-20 pb-10 sm:px-6">
        <div className="grid gap-12 lg:grid-cols-[1.4fr_1fr_1fr_1.3fr]">
          <div>
            <SarthiLogo variant="dark" fullName />
            <p className="mt-5 max-w-xs font-brand text-sm leading-relaxed text-ink-soft">
              AI voice agents for MSMEs. Every phone order, answered.
            </p>
            <Link
              href={SIGNUP_URL}
              className="mt-7 inline-flex h-11 items-center rounded-full bg-saffron px-5 font-brand text-sm font-semibold text-charcoal transition-colors hover:bg-[#ffb43d] focus-visible:ring-2 focus-visible:ring-white focus-visible:outline-none"
            >
              Start free trial
            </Link>
          </div>

          <nav aria-label="Product">
            <p className="font-brand text-xs font-bold tracking-[0.18em] text-white uppercase">Product</p>
            <ul className="mt-5 flex flex-col gap-3">
              {NAV_LINKS.map((link) => (
                <li key={link.href}>
                  <a href={link.href} className={linkClass}>
                    {link.label}
                  </a>
                </li>
              ))}
              <li>
                <Link href={DASHBOARD_URL} className={linkClass}>
                  Owner login
                </Link>
              </li>
            </ul>
          </nav>

          <nav aria-label="Company">
            <p className="font-brand text-xs font-bold tracking-[0.18em] text-white uppercase">Company</p>
            <ul className="mt-5 flex flex-col gap-3">
              <li>
                <a href="#story" className={linkClass}>
                  Why Sarthi
                </a>
              </li>
              {CONTACTS.map((c) => (
                <li key={c.tel}>
                  <a href={c.tel} className={linkClass}>
                    <span className="block font-semibold text-white">{c.name}</span>
                    <span className="block tabular-nums">{c.phoneDisplay}</span>
                  </a>
                </li>
              ))}
              <li>
                <a href={FOUNDER.whatsapp} target="_blank" rel="noopener noreferrer" className={linkClass}>
                  Message us on WhatsApp
                </a>
              </li>
              <li>
                <a href={`mailto:${CONTACT_EMAIL}`} className={linkClass}>
                  {CONTACT_EMAIL}
                </a>
              </li>
            </ul>
          </nav>

          <nav aria-label="Live demos">
            <p className="font-brand text-xs font-bold tracking-[0.18em] text-white uppercase">See it live</p>
            <ul className="mt-5 flex flex-col gap-2">
              {DEMO_STORES.map((store) => (
                <li key={store.slug}>
                  <Link
                    href={demoHref(store.slug, store.table)}
                    className="group flex items-center justify-between gap-3 rounded-[14px] border border-charcoal-line px-4 py-3 transition-colors hover:border-saffron/50 hover:bg-white/[0.03] focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
                  >
                    <span>
                      <span className="block font-brand text-sm font-semibold text-white">{store.name}</span>
                      <span className="block font-brand text-xs text-ink-soft">{store.cuisine}</span>
                    </span>
                    <ArrowUpRight
                      className="size-4 shrink-0 text-ink-soft transition-[color,transform] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-saffron"
                      aria-hidden="true"
                    />
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        </div>

        <div className="mt-16 flex flex-col gap-3 border-t border-charcoal-line pt-8 sm:flex-row sm:items-center sm:justify-between">
          <p className="font-brand text-xs text-ink-soft">© 2026 Sarthi Voice AI. All rights reserved.</p>
          <nav aria-label="Legal" className="flex gap-5 font-brand text-xs text-ink-soft">
            <Link href="/privacy" className="rounded-sm hover:text-white focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
              Privacy Policy
            </Link>
            <Link href="/terms" className="rounded-sm hover:text-white focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
              Terms of Service
            </Link>
          </nav>
          <p className="font-brand text-xs text-ink-soft">Your business, in the right direction.</p>
        </div>
      </div>
    </footer>
  );
}
