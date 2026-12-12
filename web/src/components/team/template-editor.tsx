"use client";

import { Eye, PencilLine, Save } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { AgreementText } from "@/components/legal/agreement-document";
import { Card, Field, Notice, buttonClass, inputClass, when } from "@/components/team/team-ui";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchTemplate, saveTemplate, type NdaTemplate } from "@/lib/team-api";
import { cn } from "@/lib/utils";

const PLACEHOLDERS = [
  { key: "restaurant_name", label: "Restaurant name" },
  { key: "owner_name", label: "Owner's name" },
  { key: "city", label: "City" },
  { key: "address", label: "Address" },
  { key: "owner_email", label: "Owner's Gmail" },
  { key: "date", label: "Date sent" },
];

/** The master agreement. Each save is a new version; agreements already sent to restaurants don't change. */
export function TemplateEditor() {
  const [template, setTemplate] = useState<NdaTemplate | null>(null);
  const [history, setHistory] = useState<Omit<NdaTemplate, "body">[] | null>(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let cancelled = false;
    fetchTemplate()
      .then((data) => {
        if (cancelled) return;
        setTemplate(data.template);
        setHistory(data.history);
        setTitle(data.template?.title ?? "Non-Disclosure Agreement");
        setBody(data.template?.body ?? "");
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  function insert(key: string) {
    const el = area.current;
    const token = `{{${key}}}`;
    if (!el) return setBody((b) => b + token);
    const start = el.selectionStart ?? body.length;
    const end = el.selectionEnd ?? body.length;
    setBody(body.slice(0, start) + token + body.slice(end));
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  }

  async function save() {
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const t = await saveTemplate({ title, body, change_note: note });
      setTemplate(t);
      setHistory((h) => [{ ...t }, ...(h ?? [])]);
      setNote("");
      setSaved(t.version);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const changed = template ? title !== template.title || body !== template.body : body.trim().length > 0;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
      <div>
        <p className="text-xs font-bold tracking-[0.18em] text-accent-text uppercase">Sarthi HQ</p>
        <h1 className="mt-2 text-3xl font-extrabold tracking-[-0.03em]">Agreement template</h1>
        <p className="mt-1 max-w-2xl text-[15px] text-ink-muted">
          The starting point for every restaurant&apos;s agreement. When you send one, the placeholders are filled in and you
          can change anything for that restaurant. Saving here never changes an agreement already sent.
        </p>
      </div>

      {!history && !error ? (
        <Skeleton className="h-96 rounded-[14px]" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
          <Card
            title={template ? `Version ${template.version}${changed ? " · unsaved changes" : ""}` : "New template"}
            action={
              <button type="button" onClick={() => setPreview((v) => !v)} className="inline-flex cursor-pointer items-center gap-1.5 text-sm font-semibold text-accent-text">
                {preview ? <PencilLine className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
                {preview ? "Edit" : "Preview"}
              </button>
            }
          >
            {preview ? (
              <div className="rounded-xl bg-ivory p-5 sm:p-8">
                <h2 className="text-2xl font-extrabold tracking-[-0.02em]">{title}</h2>
                <AgreementText body={body} className="mt-5" />
              </div>
            ) : (
              <div className="flex flex-col gap-4">
                <Field label="Title" htmlFor="t-title">
                  <input id="t-title" className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} />
                </Field>
                <div className="flex flex-col gap-2">
                  <span className="text-sm font-semibold">Insert</span>
                  <div className="flex flex-wrap gap-1.5">
                    {PLACEHOLDERS.map((p) => (
                      <button
                        key={p.key}
                        type="button"
                        onClick={() => insert(p.key)}
                        className="h-8 cursor-pointer rounded-full bg-ivory px-3 text-xs font-semibold ring-1 ring-line hover:ring-ink/30"
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                </div>
                <Field label="Text" htmlFor="t-body" hint="Blank lines start a new paragraph. A line like “1. Duration” becomes a heading.">
                  <textarea
                    id="t-body"
                    ref={area}
                    rows={22}
                    className={cn(inputClass, "h-auto py-3 text-[15px] leading-relaxed")}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                  />
                </Field>
              </div>
            )}
            <div className="mt-5 flex flex-col gap-3 border-t border-line pt-5">
              <Field label="What changed" htmlFor="t-note" optional>
                <input id="t-note" className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Added a clause on data retention" />
              </Field>
              {error && <Notice tone="error">{error}</Notice>}
              {saved && <Notice tone="success">Saved as version {saved}. New agreements start from it.</Notice>}
              <div>
                <button type="button" disabled={busy || !changed} onClick={() => void save()} className={buttonClass("primary", "lg")}>
                  <Save className="size-5" aria-hidden="true" /> {busy ? "Saving…" : `Save as version ${(template?.version ?? 0) + 1}`}
                </button>
              </div>
            </div>
          </Card>

          <Card title="Versions" className="h-fit">
            {history && history.length > 0 ? (
              <ol className="-my-2 divide-y divide-line">
                {history.map((h) => (
                  <li key={h.id} className="py-2.5">
                    <p className="text-sm font-semibold">v{h.version}</p>
                    <p className="text-xs text-ink-muted">
                      {when(h.created_at)}
                      {h.change_note ? ` · ${h.change_note}` : ""}
                    </p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-ink-muted">No versions yet.</p>
            )}
          </Card>
        </div>
      )}
    </main>
  );
}
