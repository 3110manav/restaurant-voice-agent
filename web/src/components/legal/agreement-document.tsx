import { signatureFont } from "@/lib/signature-fonts";
import type { Nda } from "@/lib/team-api";
import { cn } from "@/lib/utils";

/** The agreement's text as written: blank lines split paragraphs, and a short line like "1. Confidential
 * information" becomes a heading. No markup is interpreted, so what HQ typed is exactly what is shown and signed. */
export function AgreementText({ body, className }: { body: string; className?: string }) {
  const blocks = body.split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean);
  return (
    <div className={cn("flex flex-col gap-4 text-[15px] leading-relaxed text-ink", className)}>
      {blocks.map((block, i) => {
        const [first, ...rest] = block.split("\n");
        const heading = /^\d+[.)]\s+\S/.test(first) && first.length <= 80;
        return (
          <div key={i}>
            {heading ? <h3 className="text-base font-bold text-charcoal">{first}</h3> : <p className="whitespace-pre-line">{first}</p>}
            {rest.length > 0 && <p className={cn("whitespace-pre-line", heading && "mt-1")}>{rest.join("\n")}</p>}
          </div>
        );
      })}
    </div>
  );
}

function signedOn(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
}

/** Who signed, in the calligraphy they picked, with when and the text's fingerprint. */
export function SignatureBlock({ nda, restaurantName }: { nda: Nda; restaurantName: string }) {
  if (nda.status !== "signed" || !nda.signer_name || !nda.signed_at) return null;
  const font = signatureFont(nda.signature_style);
  return (
    <div className="grid gap-6 border-t border-line pt-6 sm:grid-cols-2">
      <div>
        <p className="text-xs font-bold tracking-[0.14em] text-ink-muted uppercase">Signed for {restaurantName}</p>
        <p className={cn(font.className, font.size, "mt-2 leading-tight text-charcoal")}>{nda.signer_name}</p>
        <div className="mt-1 h-px bg-ink/30" />
        <p className="mt-2 text-sm text-ink">{nda.signer_name}</p>
        {nda.signed_email && <p className="text-sm text-ink-muted">{nda.signed_email}</p>}
      </div>
      <dl className="grid content-end gap-2 text-sm">
        <div>
          <dt className="text-xs text-ink-muted">Signed on</dt>
          <dd>{signedOn(nda.signed_at)} IST</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-muted">Version</dt>
          <dd>v{nda.version}</dd>
        </div>
        {nda.body_sha256 && (
          <div>
            <dt className="text-xs text-ink-muted">Text fingerprint (SHA-256)</dt>
            <dd className="font-mono text-[11px] break-all text-ink-muted">{nda.body_sha256}</dd>
          </div>
        )}
      </dl>
    </div>
  );
}
