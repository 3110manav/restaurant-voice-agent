"use client";

import { MessageCircle, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";

import { useTeam } from "@/components/team/team-shell";
import { Card, Field, Notice, buttonClass, inputClass, when } from "@/components/team/team-ui";
import { Skeleton } from "@/components/ui/skeleton";
import { addMember, listMembers, updateMember, whatsappLink, type TeamMember, type TeamRole } from "@/lib/team-api";
import { cn } from "@/lib/utils";

const ROLE_LABEL: Record<TeamRole, string> = { admin: "HQ admin", field_agent: "Field agent" };

function invite(m: TeamMember, from: string): string | null {
  return whatsappLink(
    m.phone,
    `Hi ${m.name.split(" ")[0]}, you're on the Sarthi team. Open ${window.location.origin}/team and tap "Continue with Google" ` +
      `using ${m.email}. No password needed. – ${from}`
  );
}

/** HQ's list of who may sign in to /team: add a Gmail, pick a role, switch someone off. */
export function MembersPage() {
  const { member: me } = useTeam();
  const [members, setMembers] = useState<TeamMember[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<TeamMember | null>(null);
  const [form, setForm] = useState({ email: "", name: "", phone: "", role: "field_agent" as TeamRole });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    listMembers()
      .then((m) => !cancelled && setMembers(m))
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const m = await addMember({ ...form, phone: form.phone || undefined });
      setMembers((list) => [...(list ?? []), { ...m, restaurants: 0 }]);
      setAdded(m);
      setForm({ email: "", name: "", phone: "", role: "field_agent" });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function change(m: TeamMember, patch: Partial<Pick<TeamMember, "role" | "active">>) {
    const what = patch.active === false ? `Switch off ${m.name}? They lose access on their next click.` : null;
    if (what && !window.confirm(what)) return;
    setError(null);
    try {
      const updated = await updateMember(m.id, patch);
      setMembers((list) => (list ?? []).map((x) => (x.id === m.id ? { ...x, ...updated } : x)));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const addedInvite = added ? invite(added, me.name.split(" ")[0]) : null;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
      <div>
        <p className="text-xs font-bold tracking-[0.18em] text-accent-text uppercase">Sarthi HQ</p>
        <h1 className="mt-2 text-3xl font-extrabold tracking-[-0.03em]">Team</h1>
        <p className="mt-1 max-w-2xl text-[15px] text-ink-muted">
          Only the Gmail addresses here can open the team pages. Field agents see just the restaurants they onboarded;
          HQ admins see everything.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Card title={members ? `${members.filter((m) => m.active).length} active` : "Members"} className="order-2 lg:order-1">
          {error && (
            <div className="mb-4">
              <Notice tone="error">{error}</Notice>
            </div>
          )}
          {!members ? (
            <div className="flex flex-col gap-3">
              <Skeleton className="h-16" />
              <Skeleton className="h-16" />
            </div>
          ) : (
            <ul className="-my-3 divide-y divide-line">
              {members.map((m) => {
                const self = m.id === me.id;
                const link = invite(m, me.name.split(" ")[0]);
                return (
                  <li key={m.id} className={cn("flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between", !m.active && "opacity-60")}>
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 text-[15px] font-semibold">
                        {m.name}
                        {self && <span className="text-xs font-normal text-ink-muted">(you)</span>}
                        {!m.active && <span className="rounded-full bg-ivory px-2 py-0.5 text-xs font-semibold text-ink-muted ring-1 ring-line">Switched off</span>}
                      </p>
                      <p className="truncate text-sm text-ink-muted">{m.email}</p>
                      <p className="text-xs text-ink-muted">
                        {m.signed_in ? `Last seen ${when(m.last_seen_at)}` : "Hasn't signed in yet"}
                        {m.role === "field_agent" ? ` · ${m.restaurants ?? 0} onboarded` : ""}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        aria-label={`Role of ${m.name}`}
                        value={m.role}
                        disabled={self}
                        onChange={(e) => void change(m, { role: e.target.value as TeamRole })}
                        className="h-10 rounded-full border border-line bg-white px-3 text-sm font-medium disabled:opacity-60"
                      >
                        <option value="field_agent">{ROLE_LABEL.field_agent}</option>
                        <option value="admin">{ROLE_LABEL.admin}</option>
                      </select>
                      {!self && (
                        <button type="button" onClick={() => void change(m, { active: !m.active })} className={buttonClass(m.active ? "outline" : "primary")}>
                          {m.active ? "Switch off" : "Switch on"}
                        </button>
                      )}
                      {!m.signed_in && link && m.active && (
                        <a href={link} target="_blank" rel="noreferrer" className={buttonClass("outline")} aria-label={`Send ${m.name} the sign-in steps on WhatsApp`}>
                          <MessageCircle className="size-4" aria-hidden="true" />
                        </a>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card title="Add someone" className="order-1 h-fit lg:order-2">
          <form onSubmit={add} className="flex flex-col gap-4">
            <Field label="Gmail" htmlFor="m-email" hint="The Google account they'll sign in with.">
              <input id="m-email" type="email" required autoCapitalize="none" className={inputClass} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="ravi@gmail.com" />
            </Field>
            <Field label="Name" htmlFor="m-name">
              <input id="m-name" required className={inputClass} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Ravi Patel" />
            </Field>
            <Field label="WhatsApp number" htmlFor="m-phone" optional hint="To send them the sign-in steps.">
              <input id="m-phone" inputMode="tel" className={inputClass} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="98765 43210" />
            </Field>
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1.5 text-sm font-semibold">Role</legend>
              {(["field_agent", "admin"] as const).map((role) => (
                <label key={role} className={cn("flex cursor-pointer items-start gap-3 rounded-xl border p-3", form.role === role ? "border-charcoal" : "border-line")}>
                  <input type="radio" name="role" className="mt-1 accent-charcoal" checked={form.role === role} onChange={() => setForm({ ...form, role })} />
                  <span>
                    <span className="block text-sm font-semibold">{ROLE_LABEL[role]}</span>
                    <span className="block text-xs text-ink-muted">
                      {role === "admin" ? "Verifies, sends agreements, connects POS, manages the team." : "Onboards restaurants and follows them up."}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
            <button type="submit" disabled={busy} className={buttonClass("primary", "lg")}>
              <UserPlus className="size-5" aria-hidden="true" /> {busy ? "Adding…" : "Add to the team"}
            </button>
          </form>
          {added && (
            <div className="mt-4 flex flex-col gap-3">
              <Notice tone="success">
                {added.name} can sign in now at /team with {added.email}.
              </Notice>
              {addedInvite && (
                <a href={addedInvite} target="_blank" rel="noreferrer" className={buttonClass("accent")}>
                  <MessageCircle className="size-4" aria-hidden="true" /> Send the steps on WhatsApp
                </a>
              )}
            </div>
          )}
        </Card>
      </div>
    </main>
  );
}
