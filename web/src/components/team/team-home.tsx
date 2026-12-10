"use client";

import { ArrowRight, MessageCircle, Plus } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { useTeam } from "@/components/team/team-shell";
import { Notice, ProgressTrack, StageChip, buttonClass } from "@/components/team/team-ui";
import { Skeleton } from "@/components/ui/skeleton";
import { listAllRestaurants, listMyRestaurants, nextStep, whatsappLink, type Progress, type Stage } from "@/lib/team-api";
import { cn } from "@/lib/utils";

function greeting(): string {
  const hour = Number(new Date().toLocaleString("en-IN", { hour: "numeric", hour12: false, timeZone: "Asia/Kolkata" }));
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

/** The message an agent sends an owner who hasn't signed yet: where to go and which account to use. */
export function ownerReminder(p: Progress, agentName: string): string | null {
  const o = p.onboarding;
  if (!o) return null;
  const portal = `${window.location.origin}/owner`;
  return whatsappLink(
    o.owner_phone,
    `Hi ${o.owner_name.split(" ")[0]}, this is ${agentName} from Sarthi AI. Your agreement for ${p.name} is ready to sign. ` +
      `Open ${portal} and sign in with Google as ${o.owner_email}, then open "Agreement". It takes a minute.`
  );
}

const FILTERS: { key: string; label: string; stages: Stage[] | null }[] = [
  { key: "needs", label: "Needs HQ", stages: ["submitted", "verified", "pos_pending", "ready"] },
  { key: "owner", label: "Waiting on owner", stages: ["nda_sent"] },
  { key: "back", label: "Sent back", stages: ["changes_requested"] },
  { key: "live", label: "Live", stages: ["live"] },
  { key: "all", label: "All", stages: null },
];

export function TeamHome() {
  const { member } = useTeam();
  const hq = member.role === "admin";
  const [rows, setRows] = useState<Progress[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState(hq ? "needs" : "all");

  useEffect(() => {
    let cancelled = false;
    (hq ? listAllRestaurants() : listMyRestaurants())
      .then((r) => !cancelled && setRows(r))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [hq]);

  const counts = useMemo(() => {
    const list = rows ?? [];
    return {
      total: list.length,
      owner: list.filter((r) => r.stage === "nda_sent").length,
      live: list.filter((r) => r.stage === "live").length,
      needs: list.filter((r) => ["submitted", "verified", "pos_pending", "ready"].includes(r.stage)).length,
    };
  }, [rows]);

  const shown = useMemo(() => {
    const stages = FILTERS.find((f) => f.key === filter)?.stages;
    return (rows ?? []).filter((r) => !stages || stages.includes(r.stage));
  }, [rows, filter]);

  return (
    <>
      <section className="relative isolate overflow-hidden bg-charcoal text-white">
        <div aria-hidden="true" className="sarthi-grid-bg absolute inset-0 -z-10" />
        <div aria-hidden="true" className="absolute -right-24 -bottom-32 -z-10 opacity-[0.08]">
          <SarthiMark variant="dark" className="sarthi-spin-slow size-[380px]" title="" />
        </div>
        <div className="mx-auto w-full max-w-6xl px-4 pt-8 pb-10 sm:px-6 sm:pt-12 sm:pb-14">
          <p className="text-xs font-bold tracking-[0.18em] text-saffron uppercase">{hq ? "Sarthi HQ" : "Field team"}</p>
          <h1 className="mt-3 text-[34px] leading-[1.05] font-extrabold tracking-[-0.035em] text-balance sm:text-5xl">
            {greeting()}, {member.name.split(" ")[0]}.
          </h1>
          <p className="mt-3 max-w-xl text-base leading-relaxed text-ink-soft">
            {hq
              ? "Verify what the team brought in, send agreements, connect Petpooja, and switch restaurants live."
              : "Every restaurant you bring on is one more phone that never goes unanswered."}
          </p>
          <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:items-center">
            <Link href="/team/new" className={cn(buttonClass("accent", "lg"), "w-full sm:w-auto")}>
              <Plus className="size-5" aria-hidden="true" /> Onboard a restaurant
            </Link>
          </div>
          <dl className="mt-8 grid grid-cols-3 gap-3 sm:max-w-lg">
            {[
              { label: hq ? "Restaurants" : "Onboarded", value: counts.total },
              { label: hq ? "Need HQ" : "Waiting on owner", value: hq ? counts.needs : counts.owner },
              { label: "Live", value: counts.live },
            ].map((s) => (
              <div key={s.label} className="rounded-[14px] bg-white/5 px-3 py-3 ring-1 ring-white/10">
                <dt className="text-[11px] font-semibold tracking-wide text-ink-soft uppercase">{s.label}</dt>
                <dd className="mt-1 text-2xl font-extrabold tabular-nums">{rows ? s.value : "–"}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <main className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 className="text-xl font-extrabold tracking-[-0.02em]">{hq ? "Restaurants" : "Your restaurants"}</h2>
          {hq && (
            <div role="tablist" aria-label="Filter restaurants" className="-mx-4 flex w-[calc(100%+2rem)] gap-1.5 overflow-x-auto px-4 sm:mx-0 sm:w-auto sm:px-0">
              {FILTERS.map((f) => {
                const n = f.stages ? (rows ?? []).filter((r) => f.stages!.includes(r.stage)).length : rows?.length ?? 0;
                return (
                  <button
                    key={f.key}
                    type="button"
                    role="tab"
                    aria-selected={filter === f.key}
                    onClick={() => setFilter(f.key)}
                    className={cn(
                      "h-9 shrink-0 cursor-pointer rounded-full px-3.5 text-sm font-semibold ring-1 transition-colors",
                      filter === f.key ? "bg-charcoal text-white ring-charcoal" : "bg-white text-ink-muted ring-line hover:text-ink"
                    )}
                  >
                    {f.label} <span className="ml-1 tabular-nums opacity-70">{n}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {error && <Notice tone="error">{error}</Notice>}
        {rows === null && !error ? (
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-48 rounded-[14px]" />
            <Skeleton className="h-48 rounded-[14px]" />
          </div>
        ) : shown.length === 0 ? (
          <EmptyState hq={hq} filtered={(rows?.length ?? 0) > 0} />
        ) : (
          <ul className="grid gap-4 md:grid-cols-2">
            {shown.map((p) => (
              <li key={p.id}>
                <RestaurantCard p={p} hq={hq} agentName={member.name.split(" ")[0]} />
              </li>
            ))}
          </ul>
        )}
      </main>
    </>
  );
}

function EmptyState({ hq, filtered }: { hq: boolean; filtered: boolean }) {
  return (
    <div className="flex flex-col items-center rounded-[14px] border border-dashed border-line bg-white px-6 py-12 text-center">
      <SarthiMark variant="light" className="size-12" title="" />
      <p className="mt-4 text-base font-semibold">{filtered ? "Nothing here right now" : hq ? "No restaurants yet" : "Your first restaurant is one visit away"}</p>
      <p className="mt-1 max-w-sm text-sm text-ink-muted">
        {filtered
          ? "Try another filter."
          : "Fill in the restaurant and owner details at the restaurant. It takes about three minutes."}
      </p>
    </div>
  );
}

function RestaurantCard({ p, hq, agentName }: { p: Progress; hq: boolean; agentName: string }) {
  const o = p.onboarding;
  const remind = !hq && p.stage === "nda_sent" ? ownerReminder(p, agentName) : null;
  return (
    <article className="flex h-full flex-col rounded-[14px] border border-line bg-white p-5 transition-[border-color,box-shadow] hover:border-saffron-deep/40 hover:shadow-[0_20px_50px_-30px_rgb(28_28_30/0.3)]">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate text-lg font-bold tracking-[-0.01em]">{p.name}</h3>
          <p className="truncate text-sm text-ink-muted">
            {[o?.city, o?.owner_name, hq ? (p.onboarded_by ? `by ${p.onboarded_by.name}` : p.source === "self_signup" ? "signed up itself" : null) : null]
              .filter(Boolean)
              .join(" · ") || p.cuisine || "Restaurant"}
          </p>
        </div>
        <StageChip p={p} className="shrink-0" />
      </div>
      <div className="mt-5">
        <ProgressTrack p={p} />
      </div>
      <p className="mt-4 text-sm text-ink">{nextStep(p, hq)}</p>
      <div className="mt-auto flex flex-wrap gap-2 pt-5">
        <Link href={`/team/r/${p.id}`} className={buttonClass("primary")}>
          Open <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
        {remind && (
          <a href={remind} target="_blank" rel="noreferrer" className={buttonClass("outline")}>
            <MessageCircle className="size-4" aria-hidden="true" /> Remind on WhatsApp
          </a>
        )}
      </div>
    </article>
  );
}
