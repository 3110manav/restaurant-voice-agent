"use client";

import { ArrowLeft, ArrowRight, Check, ChefHat, Store, UserRound } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Field, Notice, buttonClass, inputClass } from "@/components/team/team-ui";
import { resubmitRestaurant, submitRestaurant, type Progress, type Submission } from "@/lib/team-api";
import { cn } from "@/lib/utils";

const EMPTY: Submission = {
  name: "",
  cuisine: "",
  owner_name: "",
  owner_phone: "",
  owner_email: "",
  city: "",
  address: "",
  uses_petpooja: true,
  pos_restaurant_id: "",
  notes: "",
};

const CUISINES = ["North Indian", "South Indian", "Gujarati", "Chinese", "Multi-cuisine", "Fast food", "Café", "Bakery", "Pizza"];
const DRAFT_KEY = "sarthi-team-onboard-draft";

const STEPS = [
  { key: "restaurant", label: "Restaurant", icon: Store },
  { key: "owner", label: "Owner", icon: UserRound },
  { key: "pos", label: "Petpooja", icon: ChefHat },
  { key: "review", label: "Review", icon: Check },
] as const;

type Errors = Partial<Record<keyof Submission, string>>;

function check(step: number, f: Submission): Errors {
  const e: Errors = {};
  if (step === 0) {
    if (f.name.trim().length < 2) e.name = "Enter the restaurant's name";
    if (f.city.trim().length < 2) e.city = "Enter the city";
  }
  if (step === 1) {
    if (f.owner_name.trim().length < 2) e.owner_name = "Enter the owner's name";
    if (f.owner_phone.replace(/\D/g, "").replace(/^(91|0)/, "").length !== 10) e.owner_phone = "Enter a 10-digit mobile number";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.owner_email.trim())) e.owner_email = "Enter the owner's email";
  }
  const posId = f.pos_restaurant_id.trim();
  if (step === 2 && f.uses_petpooja && posId && !/^[A-Za-z0-9_-]{3,64}$/.test(posId)) {
    e.pos_restaurant_id = "Letters and numbers only, like 51217 (or leave it empty)";
  }
  return e;
}

/**
 * What a field agent fills in at the restaurant, one short step at a time (it's used standing up, on a phone).
 * A new form is kept on the phone as it's typed, so a dropped connection or a closed tab loses nothing.
 */
export function OnboardForm({ initial, restaurantId, onSaved }: { initial?: Submission; restaurantId?: string; onSaved?: (p: Progress) => void }) {
  const editing = Boolean(restaurantId);
  const [form, setForm] = useState<Submission>(() => {
    if (initial) return initial;
    try {
      const saved = window.localStorage.getItem(DRAFT_KEY);
      return saved ? { ...EMPTY, ...(JSON.parse(saved) as Partial<Submission>) } : EMPTY;
    } catch {
      return EMPTY;
    }
  });
  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Progress | null>(null);
  const top = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (editing || done) return;
    try {
      window.localStorage.setItem(DRAFT_KEY, JSON.stringify(form));
    } catch {
      // private window or storage full: the form still works, it just isn't kept
    }
  }, [form, editing, done]);

  function set<K extends keyof Submission>(key: K, value: Submission[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  function go(next: number) {
    if (next > step) {
      for (let s = step; s < next; s++) {
        const found = check(s, form);
        if (Object.keys(found).length) {
          setErrors(found);
          setStep(s);
          return;
        }
      }
    }
    setErrors({});
    setStep(next);
    top.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function submit() {
    for (let s = 0; s < 3; s++) {
      const found = check(s, form);
      if (Object.keys(found).length) {
        setErrors(found);
        setStep(s);
        return;
      }
    }
    setBusy(true);
    setError(null);
    try {
      const payload = { ...form, pos_restaurant_id: form.uses_petpooja ? form.pos_restaurant_id.trim() : "" };
      const saved = editing ? await resubmitRestaurant(restaurantId!, payload) : await submitRestaurant(payload);
      if (!editing) {
        try {
          window.localStorage.removeItem(DRAFT_KEY);
        } catch {
          // nothing kept to clear
        }
      }
      setDone(saved);
      onSaved?.(saved);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (done && !editing) return <Submitted p={done} onAnother={() => { setForm(EMPTY); setStep(0); setDone(null); }} />;

  return (
    <div ref={top} className="scroll-mt-24">
      <ol className="grid grid-cols-4 gap-2" aria-label="Steps">
        {STEPS.map((s, i) => {
          const Icon = s.icon;
          const state = i < step ? "done" : i === step ? "current" : "todo";
          return (
            <li key={s.key}>
              <button
                type="button"
                onClick={() => i < step && go(i)}
                disabled={i >= step}
                aria-current={state === "current" ? "step" : undefined}
                className="flex w-full flex-col items-start gap-2 text-left disabled:cursor-default"
              >
                <span className={cn("h-1 w-full rounded-full", state === "todo" ? "bg-line" : state === "current" ? "bg-saffron" : "bg-charcoal")} />
                <span className={cn("flex items-center gap-1.5 text-xs font-semibold", state === "todo" ? "text-ink-muted" : "text-ink")}>
                  <Icon className="size-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate">{s.label}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className="mt-6 rounded-[14px] border border-line bg-white p-5 sm:p-7">
        {step === 0 && (
          <div className="flex flex-col gap-5">
            <StepTitle title="The restaurant" hint="As it should appear to guests." />
            <Field label="Restaurant name" htmlFor="name" error={errors.name}>
              <input id="name" className={inputClass} value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="Spice Route" autoComplete="off" aria-invalid={Boolean(errors.name)} />
            </Field>
            <Field label="Cuisine" htmlFor="cuisine" optional>
              <div className="flex flex-wrap gap-2">
                {CUISINES.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => set("cuisine", form.cuisine === c ? "" : c)}
                    aria-pressed={form.cuisine === c}
                    className={cn(
                      "h-10 cursor-pointer rounded-full px-4 text-sm font-medium ring-1 transition-colors",
                      form.cuisine === c ? "bg-charcoal text-white ring-charcoal" : "bg-white text-ink ring-line hover:ring-ink/30"
                    )}
                  >
                    {c}
                  </button>
                ))}
              </div>
              <input id="cuisine" className={cn(inputClass, "mt-2")} value={form.cuisine} onChange={(e) => set("cuisine", e.target.value)} placeholder="Or type it" autoComplete="off" />
            </Field>
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="City" htmlFor="city" error={errors.city}>
                <input id="city" className={inputClass} value={form.city} onChange={(e) => set("city", e.target.value)} placeholder="Ahmedabad" autoComplete="address-level2" aria-invalid={Boolean(errors.city)} />
              </Field>
              <Field label="Area / address" htmlFor="address" optional>
                <input id="address" className={inputClass} value={form.address} onChange={(e) => set("address", e.target.value)} placeholder="CG Road, Navrangpura" autoComplete="street-address" />
              </Field>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="flex flex-col gap-5">
            <StepTitle title="The owner" hint="The person who signs the agreement and runs the dashboard." />
            <Field label="Owner's full name" htmlFor="owner_name" error={errors.owner_name}>
              <input id="owner_name" className={inputClass} value={form.owner_name} onChange={(e) => set("owner_name", e.target.value)} placeholder="Asha Mehta" autoComplete="off" aria-invalid={Boolean(errors.owner_name)} />
            </Field>
            <Field label="WhatsApp number" htmlFor="owner_phone" error={errors.owner_phone}>
              <div className="flex">
                <span className="flex h-12 items-center rounded-l-xl border border-r-0 border-line bg-ivory px-3 text-base text-ink-muted">+91</span>
                <input
                  id="owner_phone"
                  className={cn(inputClass, "rounded-l-none")}
                  inputMode="tel"
                  value={form.owner_phone}
                  onChange={(e) => set("owner_phone", e.target.value)}
                  placeholder="98765 43210"
                  autoComplete="off"
                  aria-invalid={Boolean(errors.owner_phone)}
                />
              </div>
            </Field>
            <Field
              label="Owner's Gmail"
              htmlFor="owner_email"
              error={errors.owner_email}
              hint="The Google account they'll sign in with to sign the agreement. Check the spelling with them."
            >
              <input
                id="owner_email"
                type="email"
                inputMode="email"
                autoCapitalize="none"
                className={inputClass}
                value={form.owner_email}
                onChange={(e) => set("owner_email", e.target.value)}
                placeholder="spiceroute@gmail.com"
                autoComplete="off"
                aria-invalid={Boolean(errors.owner_email)}
              />
            </Field>
          </div>
        )}

        {step === 2 && (
          <div className="flex flex-col gap-5">
            <StepTitle
              title="Petpooja"
              hint="Just tell HQ whether they use Petpooja. HQ gets the keys from Petpooja after the owner signs the agreement."
            />
            {form.uses_petpooja && (
              <Field
                label="Petpooja restaurant ID"
                htmlFor="pos_restaurant_id"
                optional
                error={errors.pos_restaurant_id}
                hint="Only if the owner has it handy (on their Petpooja bill or app). It helps HQ ask Petpooja for the right outlet."
              >
                <input
                  id="pos_restaurant_id"
                  className={cn(inputClass, "font-mono tracking-wide")}
                  value={form.pos_restaurant_id}
                  onChange={(e) => set("pos_restaurant_id", e.target.value.trim())}
                  placeholder="51217"
                  autoCapitalize="none"
                  autoComplete="off"
                  spellCheck={false}
                  aria-invalid={Boolean(errors.pos_restaurant_id)}
                />
              </Field>
            )}
            <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line p-4">
              <input
                type="checkbox"
                className="mt-0.5 size-5 accent-charcoal"
                checked={!form.uses_petpooja}
                onChange={(e) => set("uses_petpooja", !e.target.checked)}
              />
              <span>
                <span className="block text-sm font-semibold">This restaurant doesn&apos;t use Petpooja</span>
                <span className="block text-sm text-ink-muted">Orders will reach the owner on WhatsApp only.</span>
              </span>
            </label>
            <Field label="Anything HQ should know" htmlFor="notes" optional>
              <textarea
                id="notes"
                rows={3}
                className={cn(inputClass, "h-auto py-3")}
                value={form.notes}
                onChange={(e) => set("notes", e.target.value)}
                placeholder="Best time to call, a manager to talk to, delivery area…"
              />
            </Field>
          </div>
        )}

        {step === 3 && (
          <div className="flex flex-col gap-5">
            <StepTitle title="Check and send to HQ" hint="Read it out to the owner once. HQ verifies it before anything goes live." />
            <dl className="divide-y divide-line rounded-xl border border-line">
              {[
                ["Restaurant", [form.name, form.cuisine].filter(Boolean).join(" · "), 0],
                ["Where", [form.address, form.city].filter(Boolean).join(", "), 0],
                ["Owner", form.owner_name, 1],
                ["WhatsApp", form.owner_phone, 1],
                ["Gmail", form.owner_email.trim().toLowerCase(), 1],
                [
                  "Petpooja",
                  form.uses_petpooja ? (form.pos_restaurant_id ? `ID ${form.pos_restaurant_id}` : "Uses Petpooja · HQ gets the keys") : "Doesn't use Petpooja",
                  2,
                ],
                ...(form.notes ? [["Notes", form.notes, 2] as const] : []),
              ].map(([label, value, s]) => (
                <div key={label as string} className="flex items-start justify-between gap-4 px-4 py-3">
                  <div className="min-w-0">
                    <dt className="text-xs font-semibold text-ink-muted">{label}</dt>
                    <dd className={cn("mt-0.5 text-[15px] break-words", label === "Petpooja" && Boolean(form.pos_restaurant_id) && form.uses_petpooja && "font-mono")}>{value || "—"}</dd>
                  </div>
                  <button type="button" onClick={() => go(s as number)} className="shrink-0 cursor-pointer text-sm font-semibold text-accent-text underline-offset-4 hover:underline">
                    Edit
                  </button>
                </div>
              ))}
            </dl>
            {error && <Notice tone="error">{error}</Notice>}
          </div>
        )}
      </div>

      <div className="sticky bottom-0 -mx-4 mt-6 flex gap-3 border-t border-line bg-ivory/95 px-4 py-4 backdrop-blur sm:static sm:mx-0 sm:border-0 sm:bg-transparent sm:p-0">
        {step > 0 ? (
          <button type="button" onClick={() => go(step - 1)} className={cn(buttonClass("outline", "lg"), "px-5")} aria-label="Back">
            <ArrowLeft className="size-5" aria-hidden="true" />
          </button>
        ) : (
          <Link href={editing ? `/team/r/${restaurantId}` : "/team"} className={cn(buttonClass("outline", "lg"))}>
            Cancel
          </Link>
        )}
        {step < 3 ? (
          <button type="button" onClick={() => go(step + 1)} className={cn(buttonClass("primary", "lg"), "flex-1 sm:flex-none")}>
            Continue <ArrowRight className="size-5" aria-hidden="true" />
          </button>
        ) : (
          <button type="button" onClick={() => void submit()} disabled={busy} className={cn(buttonClass("accent", "lg"), "flex-1 sm:flex-none")}>
            {busy ? "Sending…" : editing ? "Send the fix to HQ" : "Send to HQ"}
          </button>
        )}
      </div>
    </div>
  );
}

function StepTitle({ title, hint }: { title: string; hint: string }) {
  return (
    <div>
      <h2 className="text-2xl font-extrabold tracking-[-0.025em]">{title}</h2>
      <p className="mt-1 text-sm text-ink-muted">{hint}</p>
    </div>
  );
}

function Submitted({ p, onAnother }: { p: Progress; onAnother: () => void }) {
  const steps = [
    "HQ checks the details, usually the same day.",
    `HQ sends ${p.onboarding?.owner_name.split(" ")[0] ?? "the owner"} the agreement to sign in their Sarthi dashboard.`,
    "Once it's signed, HQ gets the keys from Petpooja, connects it and switches the restaurant live.",
  ];
  return (
    <div className="rounded-[14px] border border-line bg-white p-6 sm:p-8">
      <span className="flex size-12 items-center justify-center rounded-full bg-charcoal">
        <Check className="size-6 text-saffron" strokeWidth={3} aria-hidden="true" />
      </span>
      <h2 className="mt-5 text-3xl font-extrabold tracking-[-0.03em]">{p.name} is with HQ</h2>
      <p className="mt-2 text-base text-ink-muted">Thank the owner. Here&apos;s what happens next:</p>
      <ol className="mt-5 flex flex-col gap-3">
        {steps.map((s, i) => (
          <li key={s} className="flex gap-3">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-ivory text-xs font-bold ring-1 ring-line">{i + 1}</span>
            <span className="text-[15px]">{s}</span>
          </li>
        ))}
      </ol>
      <div className="mt-8 flex flex-col gap-3 sm:flex-row">
        <button type="button" onClick={onAnother} className={buttonClass("accent", "lg")}>
          Onboard another
        </button>
        <Link href={`/team/r/${p.id}`} className={buttonClass("outline", "lg")}>
          See {p.name}
        </Link>
      </div>
    </div>
  );
}
