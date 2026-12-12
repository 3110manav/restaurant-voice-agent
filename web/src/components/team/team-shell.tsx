"use client";

import { LogOut, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { GoogleIcon } from "@/components/brand/google-icon";
import { SarthiLogo, SarthiMark } from "@/components/brand/sarthi-mark";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { AuthRequiredError } from "@/lib/owner-api";
import { CONTACT_NAMES } from "@/lib/site";
import { getSupabase, googleSignInEnabled } from "@/lib/supabase";
import { NotOnTeamError, fetchMe, type TeamMember } from "@/lib/team-api";
import { cn } from "@/lib/utils";

const TeamContext = createContext<{ member: TeamMember; email: string } | null>(null);

/** The signed-in team member. Only usable inside <TeamShell>, which renders nothing else until there is one. */
export function useTeam() {
  const value = useContext(TeamContext);
  if (!value) throw new Error("useTeam outside TeamShell");
  return value;
}

function Loader() {
  return (
    <div className="theme-sarthi flex min-h-dvh items-center justify-center bg-ivory">
      <SarthiMark variant="light" className="sarthi-spin-slow size-12 [animation-duration:2.4s]" title="Loading" />
    </div>
  );
}

/** Every /team page: Google sign-in, then the check that HQ put this account on the team, then the page. */
export function TeamShell({ children }: { children: React.ReactNode }) {
  const { session, loading, configured } = useOwnerSession();
  if (!configured) {
    return <p className="theme-sarthi p-6 text-sm text-ink-muted">Supabase isn&apos;t configured for this site.</p>;
  }
  if (loading) return <Loader />;
  if (!session) return <TeamLogin />;
  // Keyed by the login, so switching Google accounts starts the team check again from scratch.
  return (
    <MemberGate key={session.user.id} email={session.user.email ?? ""}>
      {children}
    </MemberGate>
  );
}

function MemberGate({ email, children }: { email: string; children: React.ReactNode }) {
  const [member, setMember] = useState<TeamMember | null>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchMe()
      .then((m) => !cancelled && setMember(m))
      .catch((err: Error) => {
        if (cancelled || err instanceof AuthRequiredError) return;
        if (err instanceof NotOnTeamError) setRefused(err.message);
        else setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (refused) return <NotOnTeam email={email} message={refused} />;
  if (error) return <NotOnTeam email={email} message={error} retry />;
  if (!member) return <Loader />;
  return (
    <TeamContext.Provider value={{ member, email }}>
      <div className="theme-sarthi min-h-dvh bg-ivory text-ink">
        <TeamTopBar member={member} />
        {children}
      </div>
    </TeamContext.Provider>
  );
}

function TeamTopBar({ member }: { member: TeamMember }) {
  const pathname = usePathname();
  const links =
    member.role === "admin"
      ? [
          { href: "/owner", label: "HQ dashboard" },
          { href: "/team", label: "Onboarding" },
          { href: "/team/hq/agreement", label: "Agreement" },
          { href: "/team/hq/members", label: "Team" },
        ]
      : [{ href: "/team", label: "My restaurants" }];
  const active = (href: string) => (href === "/team" ? pathname === "/team" || pathname.startsWith("/team/r/") : pathname.startsWith(href));
  return (
    <header className="sticky top-0 z-30 bg-charcoal text-white">
      <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link href="/team" aria-label="Team home" className="rounded-md focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none">
            <SarthiLogo variant="dark" />
          </Link>
          <span className="hidden rounded-full border border-white/15 px-2.5 py-1 text-[11px] font-semibold tracking-[0.14em] text-ink-soft uppercase sm:inline">
            {member.role === "admin" ? "Sarthi HQ" : "Field team"}
          </span>
        </div>
        <nav aria-label="Team pages" className="hidden items-center gap-1 md:flex">
          {links.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              aria-current={active(l.href) ? "page" : undefined}
              className={cn(
                "rounded-full px-3.5 py-2 text-sm font-medium transition-colors focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none",
                active(l.href) ? "bg-white/10 text-white" : "text-ink-soft hover:text-white"
              )}
            >
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="flex min-w-0 items-center gap-2">
          <span className="hidden truncate text-sm text-ink-soft lg:inline">{member.name}</span>
          <button
            type="button"
            onClick={() => getSupabase().auth.signOut()}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full border border-white/15 px-3.5 text-sm font-medium text-white transition-colors hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-saffron focus-visible:outline-none"
          >
            <LogOut className="size-4" aria-hidden="true" />
            <span className="hidden sm:inline">Sign out</span>
          </button>
        </div>
      </div>
      {links.length > 1 && (
        <nav aria-label="Team pages" className="flex gap-1 overflow-x-auto px-4 pb-3 md:hidden">
          {links.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              aria-current={active(l.href) ? "page" : undefined}
              className={cn(
                "shrink-0 rounded-full px-3.5 py-1.5 text-sm font-medium",
                active(l.href) ? "bg-saffron text-charcoal" : "bg-white/5 text-ink-soft"
              )}
            >
              {l.label}
            </Link>
          ))}
        </nav>
      )}
    </header>
  );
}

/** Signed in, but HQ hasn't added this account (or switched it off). */
function NotOnTeam({ email, message, retry }: { email: string; message: string; retry?: boolean }) {
  return (
    <div className="theme-sarthi flex min-h-dvh flex-col bg-ivory px-4 py-6">
      <SarthiLogo variant="light" />
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center">
        <span className="flex size-12 items-center justify-center rounded-[14px] bg-charcoal">
          <ShieldAlert className="size-6 text-saffron" aria-hidden="true" />
        </span>
        <h1 className="mt-6 text-3xl font-extrabold tracking-[-0.03em]">{retry ? "Something went wrong" : "Not on the team yet"}</h1>
        <p className="mt-3 text-base leading-relaxed text-ink-muted">{message}</p>
        <p className="mt-2 text-sm text-ink-muted">
          Signed in as <span className="font-semibold text-ink">{email || "an account without an email"}</span>.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          {retry && (
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="h-12 cursor-pointer rounded-full bg-charcoal px-6 text-[15px] font-semibold text-white hover:bg-black"
            >
              Try again
            </button>
          )}
          <button
            type="button"
            onClick={() => getSupabase().auth.signOut()}
            className="h-12 cursor-pointer rounded-full border border-line bg-white px-6 text-[15px] font-semibold text-ink hover:border-ink/30"
          >
            Use another Google account
          </button>
        </div>
      </div>
    </div>
  );
}

/** Google first: team members have no password. Email and password only shows if Google isn't switched on yet. */
function TeamLogin() {
  const [googleReady, setGoogleReady] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    let cancelled = false;
    googleSignInEnabled().then((ok) => !cancelled && setGoogleReady(ok));
    return () => {
      cancelled = true;
    };
  }, []);

  async function google() {
    setBusy(true);
    setError(null);
    const { error: err } = await getSupabase().auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}${window.location.pathname}`, queryParams: { prompt: "select_account" } },
    });
    if (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function withPassword(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const { error: err } = await getSupabase().auth.signInWithPassword({ email, password });
    if (err) setError(err.message);
    setBusy(false);
  }

  return (
    <div className="theme-sarthi relative isolate flex min-h-dvh flex-col overflow-hidden bg-charcoal px-4 py-6 text-white sm:px-8">
      <div aria-hidden="true" className="sarthi-grid-bg absolute inset-0 -z-10" />
      <div
        aria-hidden="true"
        className="absolute top-1/4 left-1/2 -z-10 size-[520px] -translate-x-1/2 rounded-full bg-[radial-gradient(circle,rgb(245_165_36/0.18),transparent_65%)] blur-2xl"
      />
      <SarthiLogo variant="dark" />
      {/* text-white here, not only on the outer div: .theme-sarthi sets its own text colour on that element. */}
      <main className="mx-auto flex w-full max-w-[420px] flex-1 flex-col justify-center py-10 text-white">
        <SarthiMark variant="dark" className="size-20" title="" />
        <p className="mt-8 text-xs font-bold tracking-[0.18em] text-saffron uppercase">Sarthi team</p>
        <h1 className="mt-3 text-[40px] leading-[1.05] font-extrabold tracking-[-0.04em] text-balance">
          Bring the next restaurant <span className="text-saffron">on board.</span>
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-soft">
          Sign in with the Google account HQ added for you. No password to remember.
        </p>

        {googleReady !== false ? (
          <button
            type="button"
            onClick={() => void google()}
            disabled={busy || googleReady === null}
            className="mt-9 flex h-14 w-full cursor-pointer items-center justify-center gap-3 rounded-full bg-white text-base font-semibold text-ink transition-transform active:scale-[0.98] focus-visible:ring-2 focus-visible:ring-saffron focus-visible:ring-offset-2 focus-visible:ring-offset-charcoal focus-visible:outline-none disabled:opacity-60"
          >
            <GoogleIcon className="size-5" />
            {busy ? "Opening Google…" : "Continue with Google"}
          </button>
        ) : (
          <form onSubmit={withPassword} className="mt-8 flex flex-col gap-3">
            <p className="rounded-xl border border-white/15 bg-white/5 px-4 py-3 text-sm text-ink-soft">
              Google sign-in isn&apos;t switched on for this site yet. Use your email and password for now.
            </p>
            <input
              type="email"
              required
              autoComplete="email"
              placeholder="you@gmail.com"
              aria-label="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="h-12 rounded-xl border border-white/15 bg-white/5 px-4 text-base text-white outline-none placeholder:text-white/40 focus:border-saffron"
            />
            <input
              type="password"
              required
              autoComplete="current-password"
              placeholder="Password"
              aria-label="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="h-12 rounded-xl border border-white/15 bg-white/5 px-4 text-base text-white outline-none placeholder:text-white/40 focus:border-saffron"
            />
            <button type="submit" disabled={busy} className="h-12 cursor-pointer rounded-full bg-saffron text-[15px] font-semibold text-charcoal disabled:opacity-60">
              {busy ? "One moment…" : "Sign in"}
            </button>
          </form>
        )}
        {error && (
          <p role="alert" className="mt-4 rounded-xl border border-red-400/40 bg-red-500/10 px-4 py-3 text-sm text-red-100">
            {error}
          </p>
        )}
        <p className="mt-8 text-sm text-ink-soft">
          Not on the team yet? Ask {CONTACT_NAMES} to add your Gmail.
        </p>
      </main>
      <p className="text-xs text-white/40">© 2026 Sarthi AI · Your business, in the right direction.</p>
    </div>
  );
}
