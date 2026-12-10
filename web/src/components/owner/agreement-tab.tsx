"use client";

import { Check, FileSignature, Printer } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AgreementText, SignatureBlock } from "@/components/legal/agreement-document";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchOwnerNdas, signOwnerNda, type OwnerRestaurant } from "@/lib/owner-api";
import { SIGNATURE_STYLES } from "@/lib/signature-fonts";
import type { Nda, SignatureStyle } from "@/lib/team-api";
import { cn } from "@/lib/utils";

function day(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : "—";
}

/**
 * The restaurant's agreement with Sarthi: the version waiting for a signature (read it, sign it), the one in force,
 * and every earlier version. Only the owner signs; managers, staff and Sarthi HQ can read.
 */
export function AgreementTab({ restaurant, onSigned }: { restaurant: OwnerRestaurant; onSigned?: () => void }) {
  const [ndas, setNdas] = useState<Nda[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [justSigned, setJustSigned] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setNdas(await fetchOwnerNdas(restaurant.id));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [restaurant.id]);

  useEffect(() => {
    let cancelled = false;
    fetchOwnerNdas(restaurant.id)
      .then((n) => !cancelled && setNdas(n))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [restaurant.id]);

  if (error) return <p className="text-sm text-destructive">{error}</p>;
  if (!ndas) return <Skeleton className="h-96 rounded-[14px]" />;

  const pending = ndas.find((n) => n.status === "pending");
  const current = ndas.find((n) => n.status === "signed");
  const older = ndas.filter((n) => n !== pending && n !== current && n.status !== "withdrawn");

  if (!ndas.length) {
    return (
      <section className="flex flex-col items-center rounded-[14px] border border-dashed border-line bg-white px-6 py-14 text-center">
        <span className="flex size-12 items-center justify-center rounded-[14px] bg-charcoal">
          <FileSignature className="size-6 text-saffron" aria-hidden="true" />
        </span>
        <h2 className="mt-5 text-xl font-extrabold tracking-[-0.02em]">Your agreement will appear here</h2>
        <p className="mt-2 max-w-md text-[15px] text-ink-muted">
          Sarthi sends {restaurant.name}&apos;s agreement here once your details are checked. You&apos;ll read and sign it on
          this page, and {restaurant.agent_name} can start taking calls after that.
        </p>
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      {justSigned && (
        <div role="status" className="flex items-center gap-3 rounded-[14px] border border-emerald-200 bg-emerald-50 px-5 py-4">
          <Check className="size-5 text-emerald-700" aria-hidden="true" />
          <p className="text-[15px] text-emerald-900">
            Signed. Thank you. Version {justSigned} is now your agreement with Sarthi, and a copy stays here.
          </p>
        </div>
      )}

      {pending && (
        <Document nda={pending} restaurant={restaurant} highlight>
          <SignPanel
            nda={pending}
            restaurant={restaurant}
            onSigned={async (n) => {
              setJustSigned(n.version);
              await load();
              onSigned?.();
            }}
          />
        </Document>
      )}

      {current && <Document nda={current} restaurant={restaurant} collapsed={Boolean(pending)} />}

      {older.length > 0 && (
        <section className="rounded-[14px] border border-line bg-white">
          <h2 className="border-b border-line px-5 py-3.5 text-sm font-bold">Earlier versions</h2>
          <ul className="divide-y divide-line">
            {older.map((n) => (
              <li key={n.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
                <span className="text-sm">
                  v{n.version} · signed {day(n.signed_at)} by {n.signer_name}
                </span>
                <Link href={`/owner/${restaurant.id}/agreement/${n.id}`} target="_blank" className="text-sm font-semibold text-accent-text underline-offset-4 hover:underline">
                  View or print
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Document({
  nda,
  restaurant,
  highlight,
  collapsed,
  children,
}: {
  nda: Nda;
  restaurant: OwnerRestaurant;
  highlight?: boolean;
  collapsed?: boolean;
  children?: React.ReactNode;
}) {
  const [open, setOpen] = useState(!collapsed);
  const signed = nda.status === "signed";
  return (
    <section className={cn("overflow-hidden rounded-[14px] border bg-white", highlight ? "border-saffron-deep/50 shadow-[0_20px_50px_-30px_rgb(185_119_14/0.45)]" : "border-line")}>
      <header className={cn("flex flex-wrap items-center justify-between gap-3 px-5 py-4", highlight ? "bg-charcoal text-white" : "border-b border-line")}>
        <div className="min-w-0">
          <p className={cn("text-xs font-bold tracking-[0.16em] uppercase", highlight ? "text-saffron" : "text-accent-text")}>
            {signed ? "In force" : "Waiting for your signature"} · v{nda.version}
          </p>
          <h2 className="mt-1 text-lg font-extrabold tracking-[-0.01em]">{nda.title}</h2>
          <p className={cn("text-sm", highlight ? "text-ink-soft" : "text-ink-muted")}>
            {signed ? `Signed ${day(nda.signed_at)} by ${nda.signer_name}` : `Sent by Sarthi on ${day(nda.sent_at)}`}
            {nda.change_note ? ` · ${nda.change_note}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {collapsed && (
            <button type="button" onClick={() => setOpen((v) => !v)} className="cursor-pointer text-sm font-semibold text-accent-text">
              {open ? "Hide" : "Read"}
            </button>
          )}
          {signed && (
            <Link
              href={`/owner/${restaurant.id}/agreement/${nda.id}`}
              target="_blank"
              className="inline-flex h-10 items-center gap-2 rounded-full border border-line bg-white px-4 text-sm font-semibold text-ink hover:border-ink/30"
            >
              <Printer className="size-4" aria-hidden="true" /> Print or save PDF
            </Link>
          )}
        </div>
      </header>
      {open && (
        <div className="flex flex-col gap-6 p-5 sm:p-8">
          <div className={cn(!signed && "max-h-[460px] overflow-y-auto rounded-xl bg-ivory p-5 sm:p-6")}>
            <AgreementText body={nda.body ?? ""} />
          </div>
          <SignatureBlock nda={nda} restaurantName={restaurant.name} />
          {children}
        </div>
      )}
    </section>
  );
}

function SignPanel({ nda, restaurant, onSigned }: { nda: Nda; restaurant: OwnerRestaurant; onSigned: (n: Nda) => Promise<void> }) {
  const [name, setName] = useState("");
  const [style, setStyle] = useState<SignatureStyle>("great_vibes");
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (restaurant.role !== "owner") {
    return (
      <p className="rounded-xl border border-line bg-ivory px-4 py-3 text-sm text-ink-muted">
        {restaurant.role === "hq" ? "Sarthi HQ view: only the owner can sign." : "Only the restaurant's owner can sign this agreement."}
      </p>
    );
  }

  async function sign(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSigned(await signOwnerNda(restaurant.id, nda.id, { signer_name: name.trim(), signature_style: style }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const display = name.trim() || "Your name";
  return (
    <form onSubmit={sign} className="flex flex-col gap-5 border-t border-line pt-6">
      <div>
        <h3 className="text-lg font-extrabold tracking-[-0.01em]">Sign the agreement</h3>
        <p className="mt-1 text-sm text-ink-muted">Type your full name, then pick how your signature looks.</p>
      </div>
      <div className="flex flex-col gap-1.5">
        <label htmlFor="signer-name" className="text-sm font-semibold">
          Your full name
        </label>
        <input
          id="signer-name"
          required
          minLength={2}
          maxLength={80}
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Asha Mehta"
          className="h-12 rounded-xl border border-line bg-white px-4 text-base outline-none focus:border-saffron-deep focus:ring-4 focus:ring-saffron/20"
        />
      </div>
      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Signature style</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          {SIGNATURE_STYLES.map((s) => (
            <label
              key={s.key}
              className={cn(
                "relative flex min-h-[112px] cursor-pointer flex-col justify-between rounded-xl border bg-white p-4 transition-[border-color,box-shadow]",
                style === s.key ? "border-charcoal ring-2 ring-saffron/50" : "border-line hover:border-ink/30"
              )}
            >
              <input type="radio" name="signature-style" value={s.key} checked={style === s.key} onChange={() => setStyle(s.key)} className="sr-only" />
              <span className={cn(s.className, s.size, "truncate leading-tight", name.trim() ? "text-charcoal" : "text-ink-muted/50")}>{display}</span>
              <span className="mt-2 flex items-center justify-between text-xs font-semibold text-ink-muted">
                {s.label}
                {style === s.key && <Check className="size-4 text-charcoal" aria-hidden="true" />}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <label className="flex cursor-pointer items-start gap-3 rounded-xl bg-ivory p-4">
        <input type="checkbox" required checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-0.5 size-5 shrink-0 accent-charcoal" />
        <span className="text-[15px]">
          I have read this agreement (v{nda.version}) and I agree to it on behalf of <span className="font-semibold">{restaurant.name}</span>. I
          understand that typing my name and signing here is my signature.
        </span>
      </label>
      {error && (
        <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {error}
        </p>
      )}
      <div>
        <button
          type="submit"
          disabled={busy || !agree || name.trim().length < 2}
          className="inline-flex h-12 cursor-pointer items-center gap-2 rounded-full bg-saffron px-6 text-[15px] font-semibold text-charcoal transition-transform active:scale-[0.98] hover:bg-[#ffb43d] focus-visible:ring-2 focus-visible:ring-charcoal focus-visible:ring-offset-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
        >
          <FileSignature className="size-5" aria-hidden="true" /> {busy ? "Signing…" : "Sign the agreement"}
        </button>
      </div>
    </form>
  );
}
