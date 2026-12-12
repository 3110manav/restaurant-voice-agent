"use client";

import { ArrowLeft, Printer } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { SarthiLogo, SarthiMark } from "@/components/brand/sarthi-mark";
import { AgreementText, SignatureBlock } from "@/components/legal/agreement-document";
import { LoginForm } from "@/components/owner/login-form";
import { useOwnerSession } from "@/components/owner/use-owner-session";
import { fetchOwnerMenu, fetchOwnerNdas, type OwnerRestaurant } from "@/lib/owner-api";
import type { Nda } from "@/lib/team-api";

/** One agreement version as a printable page: the browser's "Save as PDF" turns it into the owner's copy. */
export function AgreementPrint({ restaurantId, ndaId }: { restaurantId: string; ndaId: string }) {
  const { session, loading } = useOwnerSession();
  if (loading) {
    return (
      <div className="theme-sarthi flex min-h-dvh items-center justify-center bg-ivory">
        <SarthiMark variant="light" className="sarthi-spin-slow size-12" title="Loading" />
      </div>
    );
  }
  if (!session) return <LoginForm />;
  return <Printable restaurantId={restaurantId} ndaId={ndaId} />;
}

function Printable({ restaurantId, ndaId }: { restaurantId: string; ndaId: string }) {
  const [restaurant, setRestaurant] = useState<OwnerRestaurant | null>(null);
  const [nda, setNda] = useState<Nda | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchOwnerMenu(restaurantId), fetchOwnerNdas(restaurantId)])
      .then(([menu, ndas]) => {
        if (cancelled) return;
        setRestaurant(menu.restaurant);
        const found = ndas.find((n) => n.id === ndaId);
        if (found) setNda(found);
        else setError("This agreement isn't in this restaurant's records.");
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [restaurantId, ndaId]);

  return (
    <div className="theme-sarthi min-h-dvh bg-ivory text-ink print:bg-white">
      <div className="sticky top-0 z-10 border-b border-line bg-ivory/95 backdrop-blur print:hidden">
        <div className="mx-auto flex max-w-[820px] items-center justify-between gap-3 px-4 py-3">
          <Link href={`/owner/${restaurantId}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-muted hover:text-ink">
            <ArrowLeft className="size-4" aria-hidden="true" /> Dashboard
          </Link>
          <button
            type="button"
            onClick={() => window.print()}
            disabled={!nda}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-charcoal px-4 text-sm font-semibold text-white hover:bg-black disabled:opacity-50"
          >
            <Printer className="size-4" aria-hidden="true" /> Print or save as PDF
          </button>
        </div>
      </div>
      <main className="mx-auto max-w-[820px] px-4 py-8 print:max-w-none print:p-0">
        {error && <p className="text-sm text-destructive">{error}</p>}
        {nda && restaurant && (
          <article className="rounded-[14px] border border-line bg-white p-6 sm:p-12 print:rounded-none print:border-0 print:p-0">
            <header className="flex items-start justify-between gap-4 border-b border-line pb-6">
              <SarthiLogo variant="light" />
              <div className="text-right text-xs text-ink-muted">
                <p>Version {nda.version}</p>
                <p>{nda.status === "signed" ? "Signed copy" : nda.status === "pending" ? "Not signed yet" : "Withdrawn, not in force"}</p>
              </div>
            </header>
            <h1 className="mt-8 text-3xl font-extrabold tracking-[-0.02em] text-charcoal">{nda.title}</h1>
            <p className="mt-1 text-sm text-ink-muted">{restaurant.name}</p>
            <AgreementText body={nda.body ?? ""} className="mt-8" />
            <div className="mt-10">
              <SignatureBlock nda={nda} restaurantName={restaurant.name} />
            </div>
          </article>
        )}
      </main>
    </div>
  );
}
