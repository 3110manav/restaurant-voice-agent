"use client";

import { ArrowLeft, Check, Eye, EyeOff, Info } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { GoogleIcon } from "@/components/brand/google-icon";
import { SarthiLogo, SarthiMark } from "@/components/brand/sarthi-mark";
import { CONTACTS } from "@/lib/site";
import { getSupabase, googleSignInEnabled } from "@/lib/supabase";
import { cn } from "@/lib/utils";

type Mode = "signin" | "signup";

const PERKS = [
  "Every call, with its transcript and order",
  "Change your menu, live on the next call",
  "Orders on WhatsApp, and in Petpooja",
];

/** A message Supabase sends back in the URL when a Google sign-in didn't go through. */
function errorFromUrl(): string | null {
  const params = new URLSearchParams(window.location.search);
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const message = params.get("error_description") ?? hash.get("error_description");
  return message ? message.replace(/\+/g, " ") : null;
}

/**
 * The owner's way in: log in or create an account, with Google or an email and password. A charcoal brand
 * panel on wide screens, the form on ivory. Only ever rendered in the browser (after the session check).
 */
export function LoginForm() {
  // The landing page's "Start free trial" links here with ?mode=signup, to open on "Create your account".
  const [mode, setMode] = useState<Mode>(() =>
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("mode") === "signup" ? "signup" : "signin"
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState<"email" | "google" | null>(null);
  const [error, setError] = useState<string | null>(() => (typeof window !== "undefined" ? errorFromUrl() : null));
  const [notice, setNotice] = useState<string | null>(null);
  const [googleReady, setGoogleReady] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    googleSignInEnabled().then((enabled) => !cancelled && setGoogleReady(enabled));
    return () => {
      cancelled = true;
    };
  }, []);

  function switchMode(next: Mode) {
    setMode(next);
    setError(null);
    setNotice(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy("email");
    setError(null);
    setNotice(null);
    const supabase = getSupabase();
    try {
      if (mode === "signin") {
        const { error: err } = await supabase.auth.signInWithPassword({ email, password });
        if (err) setError(err.message);
      } else {
        const { data, error: err } = await supabase.auth.signUp({ email, password });
        if (err) setError(err.message);
        else if (!data.session) setNotice("Check your email to confirm your account, then log in.");
      }
    } finally {
      setBusy(null);
    }
  }

  async function continueWithGoogle() {
    setError(null);
    setNotice(null);
    if (googleReady === false) {
      setNotice("Google sign-in is being switched on. For now, use your email and a password.");
      return;
    }
    setBusy("google");
    const { error: err } = await getSupabase().auth.signInWithOAuth({
      provider: "google",
      options: {
        // Back to this same page (the restaurant list, or the console the owner was opening).
        redirectTo: `${window.location.origin}${window.location.pathname}`,
        queryParams: { prompt: "select_account" },
      },
    });
    if (err) {
      setError(err.message);
      setBusy(null);
    }
  }

  const signup = mode === "signup";

  return (
    <div className="theme-sarthi grid min-h-dvh bg-ivory lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <BrandPanel />

      <main className="flex min-h-dvh flex-col px-4 py-5 sm:px-8">
        <div className="flex items-center justify-between">
          <Link href="/" aria-label="Sarthi Voice AI home" className="rounded-md focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none lg:invisible">
            <SarthiLogo variant="light" fullName />
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-medium text-ink-muted transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none"
          >
            <ArrowLeft className="size-4" aria-hidden="true" /> Back to home
          </Link>
        </div>

        <div className="mx-auto flex w-full max-w-[420px] flex-1 flex-col justify-center py-10">
          <div role="tablist" aria-label="Log in or create an account" className="grid grid-cols-2 gap-1 rounded-full border border-line bg-white p-1">
            {(["signin", "signup"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="tab"
                aria-selected={mode === m}
                onClick={() => switchMode(m)}
                className={cn(
                  "relative h-10 cursor-pointer rounded-full text-sm font-semibold transition-colors focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none",
                  mode === m ? "text-white" : "text-ink-muted hover:text-ink"
                )}
              >
                {mode === m && (
                  <motion.span layoutId="auth-tab" className="absolute inset-0 rounded-full bg-charcoal" transition={{ type: "spring", stiffness: 420, damping: 34 }} />
                )}
                <span className="relative">{m === "signin" ? "Log in" : "Create account"}</span>
              </button>
            ))}
          </div>

          <motion.div key={mode} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
            <h1 className="mt-9 text-[32px] leading-tight font-extrabold tracking-[-0.03em] text-ink">
              {signup ? "Set up your restaurant" : "Welcome back"}
            </h1>
            <p className="mt-2 text-base text-ink-muted">
              {signup
                ? "Create your account and Sarthi starts answering your phone orders."
                : "Log in to see tonight's calls and orders."}
            </p>
          </motion.div>

          <button
            type="button"
            onClick={() => void continueWithGoogle()}
            disabled={busy !== null}
            className="mt-8 flex h-12 w-full cursor-pointer items-center justify-center gap-3 rounded-full border border-line bg-white text-[15px] font-semibold text-ink transition-[border-color,box-shadow] hover:border-ink/30 hover:shadow-[0_6px_20px_-12px_rgb(28_28_30/0.35)] focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          >
            <GoogleIcon className="size-5" />
            {busy === "google" ? "Opening Google…" : "Continue with Google"}
          </button>

          <div className="my-6 flex items-center gap-3 text-xs font-medium text-ink-muted">
            <span className="h-px flex-1 bg-line" />
            or with your email
            <span className="h-px flex-1 bg-line" />
          </div>

          <form onSubmit={submit} className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="owner-email" className="text-sm font-semibold text-ink">
                {signup ? "Restaurant email" : "Email"}
              </label>
              <input
                id="owner-email"
                type="email"
                required
                autoComplete="email"
                placeholder="yourrestaurant@gmail.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="h-12 rounded-xl border border-line bg-white px-4 text-base text-ink transition-[border-color,box-shadow] outline-none placeholder:text-ink-muted/60 focus:border-saffron-deep focus:ring-4 focus:ring-saffron/20"
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="owner-password" className="text-sm font-semibold text-ink">
                Password
              </label>
              <div className="relative">
                <input
                  id="owner-password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={6}
                  autoComplete={signup ? "new-password" : "current-password"}
                  placeholder={signup ? "At least 6 characters" : "Your password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="h-12 w-full rounded-xl border border-line bg-white pr-12 pl-4 text-base text-ink transition-[border-color,box-shadow] outline-none placeholder:text-ink-muted/60 focus:border-saffron-deep focus:ring-4 focus:ring-saffron/20"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute top-1/2 right-1.5 flex size-9 -translate-y-1/2 cursor-pointer items-center justify-center rounded-lg text-ink-muted hover:text-ink focus-visible:ring-2 focus-visible:ring-saffron-deep focus-visible:outline-none"
                >
                  {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </div>

            {error && (
              <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
                {error}
              </p>
            )}
            {notice && (
              <p role="status" className="rounded-xl border border-line bg-white px-4 py-3 text-sm text-ink">
                {notice}
              </p>
            )}

            <button
              type="submit"
              disabled={busy !== null}
              className="mt-1 h-12 cursor-pointer rounded-full bg-saffron text-[15px] font-semibold text-charcoal transition-[transform,background-color] hover:bg-[#ffb43d] active:scale-[0.98] focus-visible:ring-2 focus-visible:ring-charcoal focus-visible:ring-offset-2 focus-visible:ring-offset-ivory focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy === "email" ? "One moment…" : signup ? "Create account" : "Log in"}
            </button>
          </form>

          <div className="mt-6 flex gap-3 rounded-2xl border border-line bg-white p-4">
            <Info className="mt-0.5 size-4 shrink-0 text-saffron-deep" aria-hidden="true" />
            <p className="text-sm leading-relaxed text-ink-muted">
              {signup ? (
                <>
                  <span className="font-semibold text-ink">Use your restaurant&apos;s own email, ideally its Gmail.</span> Your
                  restaurant stays linked to the email you sign up with, and it can&apos;t be changed later.
                </>
              ) : (
                <>Log in with the email your restaurant is linked to, with Google or your password.</>
              )}
            </p>
          </div>

          <p className="mt-6 text-center text-sm text-ink-muted">
            {signup ? "Already have an account? " : "New to Sarthi? "}
            <button
              type="button"
              onClick={() => switchMode(signup ? "signin" : "signup")}
              className="cursor-pointer font-semibold text-accent-text underline-offset-4 hover:underline"
            >
              {signup ? "Log in" : "Create an account"}
            </button>
          </p>
        </div>

        <p className="text-center text-xs text-ink-muted lg:text-left">© 2026 Sarthi Voice AI · Your business, in the right direction.</p>
      </main>
    </div>
  );
}

/** The left half on wide screens: the brand, the promise, and who to call. */
function BrandPanel() {
  return (
    <aside className="relative isolate hidden overflow-hidden bg-charcoal p-10 text-white lg:flex lg:flex-col xl:p-14">
      <div aria-hidden="true" className="sarthi-grid-bg absolute inset-0 -z-10" />
      <div aria-hidden="true" className="absolute -right-40 -bottom-40 -z-10 opacity-[0.07]">
        <SarthiMark variant="dark" className="sarthi-spin-slow size-[560px]" title="" />
      </div>
      <div
        aria-hidden="true"
        className="absolute top-1/3 left-1/3 -z-10 size-[480px] rounded-full bg-[radial-gradient(circle,rgb(245_165_36/0.16),transparent_65%)] blur-2xl"
      />

      <Link href="/" aria-label="Sarthi Voice AI home" className="w-fit rounded-md focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
        <SarthiLogo variant="dark" fullName />
      </Link>

      <div className="mt-auto max-w-lg">
        <p className="text-xs font-bold tracking-[0.18em] text-saffron uppercase">Owner dashboard</p>
        <h2 className="mt-5 text-5xl leading-[1.04] font-extrabold tracking-[-0.04em] text-balance">
          Every phone order, <span className="text-saffron">answered.</span>
        </h2>
        <p className="mt-5 text-lg leading-relaxed text-ink-soft">
          See what came in while you were busy, keep your menu up to date, and tell Sarthi how your restaurant works.
        </p>
        <ul className="mt-8 flex flex-col gap-3">
          {PERKS.map((perk) => (
            <li key={perk} className="flex items-center gap-3 text-base text-white">
              <span className="flex size-6 items-center justify-center rounded-full bg-saffron/15">
                <Check className="size-3.5 text-saffron" aria-hidden="true" />
              </span>
              {perk}
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-14 border-t border-white/10 pt-6">
        <p className="text-sm text-ink-soft">Need a hand getting set up?</p>
        <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
          {CONTACTS.map((c) => (
            <li key={c.tel}>
              <a href={c.tel} className="text-sm font-semibold text-white underline-offset-4 hover:underline">
                {c.name} · <span className="tabular-nums">{c.phoneDisplay}</span>
              </a>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
