"use client";

import { Menu, X } from "lucide-react";
import { AnimatePresence, motion, useMotionValueEvent, useScroll } from "motion/react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { SarthiLogo } from "@/components/brand/sarthi-mark";
import { DASHBOARD_URL, NAV_LINKS, SIGNUP_URL } from "@/lib/site";
import { cn } from "@/lib/utils";

/** The top bar: transparent over the hero, a charcoal glass bar once the page scrolls. */
export function LandingNav() {
  const { scrollY } = useScroll();
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useMotionValueEvent(scrollY, "change", (y) => setScrolled(y > 24));

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header
      className={cn(
        "fixed inset-x-0 top-0 z-50 transition-[background-color,border-color,backdrop-filter] duration-300",
        open
          ? "border-b border-white/10 bg-charcoal"
          : scrolled
            ? "border-b border-white/10 bg-charcoal/80 backdrop-blur-xl"
            : "border-b border-transparent bg-transparent"
      )}
    >
      <nav aria-label="Main" className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between px-4 sm:px-6">
        <Link href="/" aria-label="Sarthi Voice AI home" className="rounded-md focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
          <SarthiLogo variant="dark" fullName />
        </Link>

        <ul className="hidden items-center gap-1 lg:flex">
          {NAV_LINKS.map((link) => (
            <li key={link.href}>
              <a
                href={link.href}
                className="rounded-full px-3.5 py-2 font-brand text-sm font-medium text-ink-soft transition-colors hover:text-white focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
              >
                {link.label}
              </a>
            </li>
          ))}
        </ul>

        <div className="flex items-center gap-2">
          <Link
            href={DASHBOARD_URL}
            className="hidden rounded-full px-4 py-2 font-brand text-sm font-medium text-white transition-colors hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none sm:inline-flex"
          >
            Log in
          </Link>
          <Link
            href={SIGNUP_URL}
            className="hidden h-10 items-center rounded-full bg-saffron px-5 font-brand text-sm font-semibold text-charcoal transition-[transform,background-color] hover:bg-[#ffb43d] active:scale-[0.97] focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal focus-visible:outline-none sm:inline-flex"
          >
            Start free trial
          </Link>
          <button
            type="button"
            className="flex size-11 items-center justify-center rounded-full text-white hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none lg:hidden"
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
            aria-controls="mobile-menu"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
      </nav>

      <AnimatePresence>
        {open && (
          <motion.div
            id="mobile-menu"
            className="overflow-hidden border-t border-white/10 lg:hidden"
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.2 }}
          >
            <ul className="flex flex-col px-4 py-3">
              {NAV_LINKS.map((link) => (
                <li key={link.href}>
                  <a
                    href={link.href}
                    onClick={() => setOpen(false)}
                    className="flex h-12 items-center font-brand text-base font-medium text-white"
                  >
                    {link.label}
                  </a>
                </li>
              ))}
              <li className="mt-2 grid grid-cols-2 gap-2 pb-2">
                <Link
                  href={DASHBOARD_URL}
                  className="flex h-12 items-center justify-center rounded-full border border-white/20 font-brand text-sm font-medium text-white"
                >
                  Log in
                </Link>
                <Link
                  href={SIGNUP_URL}
                  className="flex h-12 items-center justify-center rounded-full bg-saffron font-brand text-sm font-semibold text-charcoal"
                >
                  Start free trial
                </Link>
              </li>
            </ul>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}
