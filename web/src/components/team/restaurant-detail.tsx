"use client";

import { ExternalLink, FileSignature, MessageCircle, Pencil, Plug, Power, Send, ShieldCheck, Undo2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AgreementText, SignatureBlock } from "@/components/legal/agreement-document";
import { OnboardForm } from "@/components/team/onboard-form";
import { ownerReminder } from "@/components/team/team-home";
import { useTeam } from "@/components/team/team-shell";
import { BackLink, Card, Field, Notice, ProgressTrack, StageChip, buttonClass, day, inputClass, when } from "@/components/team/team-ui";
import { Skeleton } from "@/components/ui/skeleton";
import {
  fetchRestaurant,
  fetchRestaurantNdas,
  nextStep,
  reviewRestaurant,
  sendNda,
  setRestaurantStatus,
  whatsappLink,
  withdrawNda,
  type Nda,
  type Progress,
} from "@/lib/team-api";
import { cn } from "@/lib/utils";

export function RestaurantDetail({ id }: { id: string }) {
  const { member } = useTeam();
  const hq = member.role === "admin";
  const [p, setP] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);

  const reload = useCallback(async () => {
    try {
      setP(await fetchRestaurant(id));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    fetchRestaurant(id)
      .then((r) => !cancelled && setP(r))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (error && !p) {
    return (
      <main className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
        <BackLink href="/team">All restaurants</BackLink>
        <div className="mt-6">
          <Notice tone="error">{error}</Notice>
        </div>
      </main>
    );
  }
  if (!p) {
    return (
      <main className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-4 py-8 sm:px-6">
        <Skeleton className="h-24 rounded-[14px]" />
        <Skeleton className="h-64 rounded-[14px]" />
      </main>
    );
  }

  const o = p.onboarding;
  const canEdit = Boolean(o) && o!.review_state !== "verified";

  if (editing && o) {
    return (
      <main className="mx-auto w-full max-w-2xl px-4 py-8 sm:px-6">
        <button type="button" onClick={() => setEditing(false)} className="text-sm font-medium text-ink-muted hover:text-ink">
          ← Back to {p.name}
        </button>
        <h1 className="mt-4 mb-6 text-3xl font-extrabold tracking-[-0.03em]">Fix the details</h1>
        <OnboardForm
          restaurantId={p.id}
          initial={{
            name: p.name,
            cuisine: p.cuisine ?? "",
            owner_name: o.owner_name,
            owner_phone: o.owner_phone.replace(/^\+91/, ""),
            owner_email: o.owner_email,
            city: o.city ?? "",
            address: o.address ?? "",
            uses_petpooja: o.uses_petpooja,
            pos_restaurant_id: o.pos_restaurant_id ?? "",
            notes: o.notes,
          }}
          onSaved={(saved) => {
            setP(saved);
            setEditing(false);
          }}
        />
      </main>
    );
  }

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col gap-5 px-4 py-8 sm:px-6">
      <BackLink href="/team">{hq ? "All restaurants" : "Your restaurants"}</BackLink>

      <section className="rounded-[14px] border border-line bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-3xl font-extrabold tracking-[-0.03em]">{p.name}</h1>
            <p className="mt-1 text-sm text-ink-muted">
              {[p.cuisine, o?.city].filter(Boolean).join(" · ")}
              {p.onboarded_by ? ` · onboarded by ${p.onboarded_by.name}` : p.source === "self_signup" ? " · signed up by itself" : ""}
              {p.created_at ? ` on ${day(p.created_at)}` : ""}
            </p>
          </div>
          <StageChip p={p} />
        </div>
        <div className="mt-6">
          <ProgressTrack p={p} size="lg" />
        </div>
        <p className="mt-5 text-[15px]">{nextStep(p, hq)}</p>
      </section>

      {o?.review_state === "changes_requested" && (
        <div className="flex flex-col gap-3 rounded-[14px] border border-red-200 bg-red-50 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-bold text-red-900">HQ sent this back</p>
            <p className="mt-1 text-[15px] text-red-900">{o.review_note}</p>
          </div>
          {!hq && (
            <button type="button" onClick={() => setEditing(true)} className={buttonClass("primary")}>
              <Pencil className="size-4" aria-hidden="true" /> Fix and resend
            </button>
          )}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-5">
          {o ? (
            <Card
              title="Details"
              action={
                canEdit && (
                  <button type="button" onClick={() => setEditing(true)} className="inline-flex cursor-pointer items-center gap-1.5 text-sm font-semibold text-accent-text">
                    <Pencil className="size-3.5" aria-hidden="true" /> Edit
                  </button>
                )
              }
            >
              <dl className="grid gap-4 sm:grid-cols-2">
                <Item label="Owner" value={o.owner_name} />
                <Item label="WhatsApp" value={<a className="underline-offset-4 hover:underline" href={`tel:${o.owner_phone}`}>{o.owner_phone}</a>} />
                <Item label="Gmail" value={o.owner_email} />
                <Item label="Address" value={[o.address, o.city].filter(Boolean).join(", ")} />
                <Item
                  label="Petpooja"
                  value={
                    !o.uses_petpooja ? "Doesn't use Petpooja" : o.pos_restaurant_id ? <span className="font-mono">ID {o.pos_restaurant_id}</span> : "Uses Petpooja · ID not given"
                  }
                />
                <Item label="Sent to HQ" value={when(o.created_at)} />
                {o.notes && <Item label="Notes" value={o.notes} wide />}
              </dl>
            </Card>
          ) : (
            <Card title="Details">
              <p className="text-sm text-ink-muted">This restaurant signed up on its own, so there are no field details. The owner already has dashboard access.</p>
            </Card>
          )}
          {o && <OwnerAccess p={p} agentName={member.name.split(" ")[0]} />}
        </div>

        <div className="flex flex-col gap-5">
          {hq ? (
            <>
              {o && o.review_state !== "verified" && <ReviewPanel p={p} onChanged={setP} />}
              <AgreementPanel p={p} onChanged={reload} />
              <PosPanel p={p} />
              <LivePanel p={p} onChanged={setP} />
            </>
          ) : (
            <Card title="What HQ does next">
              <ul className="flex flex-col gap-3 text-[15px]">
                <Todo done={p.checklist.details === "verified"} text="Verifies the details" />
                <Todo done={p.checklist.nda !== "none"} text="Sends the owner the agreement" />
                <Todo done={p.checklist.nda === "signed"} text="Owner signs it in their dashboard" />
                {p.checklist.pos !== "not_needed" && <Todo done={p.checklist.pos !== "none"} text="Connects Petpooja" />}
                <Todo done={p.checklist.live} text="Switches the restaurant live" />
              </ul>
            </Card>
          )}
        </div>
      </div>
    </main>
  );
}

function Item({ label, value, wide }: { label: string; value: React.ReactNode; wide?: boolean }) {
  return (
    <div className={cn("min-w-0", wide && "sm:col-span-2")}>
      <dt className="text-xs font-semibold text-ink-muted">{label}</dt>
      <dd className="mt-0.5 text-[15px] break-words">{value || "—"}</dd>
    </div>
  );
}

function Todo({ done, text }: { done: boolean; text: string }) {
  return (
    <li className="flex items-center gap-3">
      <span className={cn("size-2.5 shrink-0 rounded-full", done ? "bg-charcoal" : "bg-line")} aria-hidden="true" />
      <span className={done ? "text-ink" : "text-ink-muted"}>{text}</span>
      <span className="sr-only">{done ? "(done)" : "(to do)"}</span>
    </li>
  );
}

/** How the owner gets into their dashboard, and a WhatsApp message that tells them. */
function OwnerAccess({ p, agentName }: { p: Progress; agentName: string }) {
  const o = p.onboarding!;
  const portal = `${window.location.origin}/owner`;
  const reminder = p.stage === "nda_sent" ? ownerReminder(p, agentName) : null;
  const howTo = whatsappLink(
    o.owner_phone,
    `Hi ${o.owner_name.split(" ")[0]}, this is ${agentName} from Sarthi AI. Your Sarthi dashboard for ${p.name} is at ${portal}. ` +
      `Sign in with Google as ${o.owner_email}.`
  );
  const link = reminder ?? howTo;
  return (
    <Card title="Owner's dashboard">
      <p className="text-[15px]">
        {o.owner_name.split(" ")[0]} signs in at <span className="font-semibold">{portal.replace(/^https?:\/\//, "")}</span> with Google as{" "}
        <span className="font-semibold">{o.owner_email}</span>.
      </p>
      <p className="mt-2 text-sm text-ink-muted">
        {o.owner_linked
          ? "They've signed in and are linked to this restaurant."
          : o.review_state === "verified"
            ? "They haven't signed in yet."
            : "They get access once HQ verifies the details."}
      </p>
      {link && o.review_state === "verified" && (
        <a href={link} target="_blank" rel="noreferrer" className={cn(buttonClass("outline"), "mt-4")}>
          <MessageCircle className="size-4" aria-hidden="true" /> {reminder ? "Remind to sign" : "Send sign-in steps"} on WhatsApp
        </a>
      )}
    </Card>
  );
}

// ----------------------------------------------------------------------- HQ --

function ReviewPanel({ p, onChanged }: { p: Progress; onChanged: (p: Progress) => void }) {
  const [note, setNote] = useState("");
  const [sendingBack, setSendingBack] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(decision: "verified" | "changes_requested") {
    setBusy(true);
    setError(null);
    try {
      onChanged(await reviewRestaurant(p.id, decision, decision === "changes_requested" ? note : undefined));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Review the details">
      <p className="text-sm text-ink-muted">
        Call the owner if anything looks off. Verifying lets the owner into their dashboard with the Gmail above.
      </p>
      {sendingBack && (
        <div className="mt-4">
          <Field label="What should the agent fix?" htmlFor="review-note">
            <textarea id="review-note" rows={3} className={cn(inputClass, "h-auto py-3")} value={note} onChange={(e) => setNote(e.target.value)} placeholder="The Gmail bounces; please confirm it with the owner." />
          </Field>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {sendingBack ? (
          <>
            <button type="button" disabled={busy || note.trim().length < 3} onClick={() => void decide("changes_requested")} className={buttonClass("danger")}>
              <Undo2 className="size-4" aria-hidden="true" /> Send back
            </button>
            <button type="button" onClick={() => setSendingBack(false)} className={buttonClass("outline")}>
              Cancel
            </button>
          </>
        ) : (
          <>
            <button type="button" disabled={busy} onClick={() => void decide("verified")} className={buttonClass("primary")}>
              <ShieldCheck className="size-4" aria-hidden="true" /> Verify
            </button>
            <button type="button" onClick={() => setSendingBack(true)} className={buttonClass("outline")}>
              Send back to the agent
            </button>
          </>
        )}
      </div>
    </Card>
  );
}

const NDA_STATUS: Record<Nda["status"], string> = { pending: "Waiting for signature", signed: "Signed", withdrawn: "Withdrawn" };

function AgreementPanel({ p, onChanged }: { p: Progress; onChanged: () => Promise<void> }) {
  const [ndas, setNdas] = useState<Nda[] | null>(null);
  const [draft, setDraft] = useState<{ title: string; body: string; template_version: number } | null>(null);
  const [composing, setComposing] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const data = await fetchRestaurantNdas(p.id);
    setNdas(data.ndas);
    setDraft(data.draft);
  }, [p.id]);

  useEffect(() => {
    let cancelled = false;
    fetchRestaurantNdas(p.id)
      .then((data) => {
        if (cancelled) return;
        setNdas(data.ndas);
        setDraft(data.draft);
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [p.id]);

  function compose() {
    const latest = ndas?.[0];
    // A new version starts from the last one sent (small per-restaurant changes); the first from the template.
    setTitle(latest?.title ?? draft?.title ?? "Non-Disclosure Agreement");
    setBody(latest?.body ?? draft?.body ?? "");
    setNote("");
    setComposing(true);
    setError(null);
  }

  async function send() {
    const replacing = ndas?.find((n) => n.status === "pending");
    if (replacing && !window.confirm(`v${replacing.version} hasn't been signed yet. Withdraw it and send this one instead?`)) return;
    setBusy(true);
    setError(null);
    try {
      await sendNda(p.id, { title, body, change_note: note, template_version: ndas?.length ? null : draft?.template_version ?? null });
      setComposing(false);
      await load();
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(nda: Nda) {
    if (!window.confirm(`Withdraw v${nda.version}? The owner won't be able to sign it.`)) return;
    try {
      await withdrawNda(p.id, nda.id);
      await load();
      await onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const blocked = p.checklist.details !== "verified";
  return (
    <Card
      title="Agreement"
      action={
        !composing &&
        !blocked && (
          <button type="button" onClick={compose} disabled={!ndas} className="inline-flex cursor-pointer items-center gap-1.5 text-sm font-semibold text-accent-text disabled:opacity-50">
            <FileSignature className="size-4" aria-hidden="true" /> {ndas?.length ? "New version" : "Prepare"}
          </button>
        )
      }
    >
      {blocked && <p className="text-sm text-ink-muted">Verify the details first. The agreement is filled in from them.</p>}
      {composing && (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-ink-muted">
            {ndas?.length
              ? `Starts from v${ndas[0].version}. Change what's needed for this restaurant; the owner signs exactly this text.`
              : "Filled in from the template for this restaurant. Change what's needed; the owner signs exactly this text."}
          </p>
          <Field label="Title" htmlFor="nda-title">
            <input id="nda-title" className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="Text" htmlFor="nda-body" hint="Blank lines start a new paragraph. A line like “1. Duration” becomes a heading.">
            <textarea id="nda-body" rows={16} className={cn(inputClass, "h-auto py-3 text-[15px] leading-relaxed")} value={body} onChange={(e) => setBody(e.target.value)} />
          </Field>
          <Field label="What changed" htmlFor="nda-note" optional hint="Shown to the owner with the new version.">
            <input id="nda-note" className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} placeholder={ndas?.length ? "Notice period changed to 30 days" : "First agreement"} />
          </Field>
          {error && <Notice tone="error">{error}</Notice>}
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy || body.trim().length < 50} onClick={() => void send()} className={buttonClass("primary")}>
              <Send className="size-4" aria-hidden="true" /> {busy ? "Sending…" : `Send v${(ndas?.[0]?.version ?? 0) + 1} to the owner`}
            </button>
            <button type="button" onClick={() => setComposing(false)} className={buttonClass("outline")}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {!composing && ndas && ndas.length === 0 && !blocked && (
        <p className="text-sm text-ink-muted">Nothing sent yet. Prepare the agreement from the template, check it, and send it.</p>
      )}
      {!composing && error && <Notice tone="error">{error}</Notice>}
      {!composing && ndas && ndas.length > 0 && (
        <ul className="flex flex-col divide-y divide-line">
          {ndas.map((n) => (
            <li key={n.id} className="py-3 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-[15px] font-semibold">
                    v{n.version} · <span className={cn(n.status === "signed" ? "text-emerald-700" : n.status === "pending" ? "text-accent-text" : "text-ink-muted")}>{NDA_STATUS[n.status]}</span>
                  </p>
                  <p className="text-xs text-ink-muted">
                    Sent {when(n.sent_at)}
                    {n.signed_at ? ` · signed ${when(n.signed_at)} by ${n.signer_name}` : ""}
                    {n.change_note ? ` · ${n.change_note}` : ""}
                  </p>
                </div>
                <div className="flex gap-3 text-sm font-semibold">
                  <button type="button" className="cursor-pointer text-accent-text" onClick={() => setOpen(open === n.id ? null : n.id)}>
                    {open === n.id ? "Hide" : "Read"}
                  </button>
                  {n.status === "pending" && (
                    <button type="button" className="cursor-pointer text-red-700" onClick={() => void withdraw(n)}>
                      Withdraw
                    </button>
                  )}
                </div>
              </div>
              {open === n.id && n.body && (
                <div className="mt-3 flex max-h-[420px] flex-col gap-5 overflow-y-auto rounded-xl bg-ivory p-4">
                  <AgreementText body={n.body} className="text-sm" />
                  <SignatureBlock nda={n} restaurantName={p.name} />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function PosPanel({ p }: { p: Progress }) {
  const petpoojaId = p.onboarding?.pos_restaurant_id;
  const signed = p.checklist.nda === "signed";
  if (p.checklist.pos === "not_needed") {
    return (
      <Card title="Petpooja">
        <p className="text-sm text-ink-muted">This restaurant doesn&apos;t use Petpooja. Orders reach the owner on WhatsApp.</p>
      </Card>
    );
  }
  // The field ID is only a pointer for Petpooja; the restaurant code to connect with comes in Petpooja's mail.
  const query = new URLSearchParams({ restaurant: p.id });
  return (
    <Card title="Petpooja">
      <p className="text-[15px]">
        {p.checklist.pos === "live"
          ? "Connected. Orders go to the kitchen POS."
          : p.checklist.pos === "connected"
            ? "Connected. Menu and stock follow the POS; switch order relay live on the POS page when ready."
            : signed
              ? "Agreement signed. Ask Petpooja to map this outlet to Sarthi; they mail the Restaurant Code, app key, app secret and access token. Enter them here."
              : "Not connected yet. Once the owner signs the agreement, ask Petpooja for this outlet's code and keys."}
      </p>
      {petpoojaId && (
        <p className="mt-1 text-sm text-ink-muted">
          Petpooja ID from the field: <span className="font-mono text-ink">{petpoojaId}</span> (give it to Petpooja)
        </p>
      )}
      <Link href={`/admin/onboarding?${query}`} className={cn(buttonClass(p.checklist.pos === "none" ? "primary" : "outline"), "mt-4")}>
        <Plug className="size-4" aria-hidden="true" /> {p.checklist.pos === "none" ? "Connect Petpooja" : "Open POS settings"}
        <ExternalLink className="size-3.5 opacity-60" aria-hidden="true" />
      </Link>
    </Card>
  );
}

function LivePanel({ p, onChanged }: { p: Progress; onChanged: (p: Progress) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const signed = p.checklist.nda === "signed";

  async function set(status: "draft" | "live") {
    const q =
      status === "live"
        ? `Switch ${p.name} live? Sarthi starts answering its calls and guests can order.`
        : `Take ${p.name} back to draft? Sarthi stops answering its calls.`;
    if (!window.confirm(q)) return;
    setBusy(true);
    setError(null);
    try {
      onChanged(await setRestaurantStatus(p.id, status));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Go live">
      {p.checklist.live ? (
        <p className="text-[15px]">Live. Sarthi is answering this restaurant&apos;s calls.</p>
      ) : signed ? (
        <p className="text-[15px]">The agreement is signed. It can go live whenever you&apos;re ready.</p>
      ) : (
        <p className="text-[15px] text-ink-muted">Locked until the owner signs the agreement.</p>
      )}
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <div className="mt-4">
        {p.checklist.live ? (
          <button type="button" disabled={busy} onClick={() => void set("draft")} className={buttonClass("danger")}>
            <Power className="size-4" aria-hidden="true" /> Back to draft
          </button>
        ) : (
          <button type="button" disabled={busy || !signed} onClick={() => void set("live")} className={buttonClass("accent")}>
            <Power className="size-4" aria-hidden="true" /> Switch live
          </button>
        )}
      </div>
    </Card>
  );
}
