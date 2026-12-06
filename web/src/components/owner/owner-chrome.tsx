"use client";

import { LogOut } from "lucide-react";
import Link from "next/link";

import { SarthiLogo } from "@/components/brand/sarthi-mark";
import { getSupabase } from "@/lib/supabase";
import { cn } from "@/lib/utils";

/** The charcoal Sarthi AI bar across the top of the owner's pages: the brand, who is logged in, and log out. */
export function SarthiTopBar({ email, className, children }: { email?: string; className?: string; children?: React.ReactNode }) {
  return (
    <header className={cn("sticky top-0 z-30 bg-charcoal text-white", className)}>
      <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link href="/owner" aria-label="Your restaurants" className="rounded-md focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
            <SarthiLogo variant="dark" />
          </Link>
          <span className="hidden rounded-full border border-white/15 px-2.5 py-1 text-[11px] font-semibold tracking-[0.14em] text-ink-soft uppercase sm:inline">
            Owner dashboard
          </span>
        </div>
        <div className="flex min-w-0 items-center gap-2">
          {children}
          {email && <span className="hidden truncate text-sm text-ink-soft md:inline">{email}</span>}
          {email && (
            <button
              type="button"
              onClick={() => getSupabase().auth.signOut()}
              className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-full border border-white/15 px-3.5 text-sm font-medium text-white transition-colors hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
            >
              <LogOut className="size-4" aria-hidden="true" />
              <span className="hidden sm:inline">Log out</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

/** The restaurant's own initial tile, in its own colour. */
export function RestaurantTile({ name, color, textColor, className }: { name: string; color: string; textColor: string; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn("flex shrink-0 items-center justify-center rounded-xl font-semibold", className)}
      style={{ background: color, color: textColor }}
    >
      {name.trim().charAt(0).toUpperCase()}
    </span>
  );
}
