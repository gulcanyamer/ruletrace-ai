import Link from "next/link";
import { ShieldAlert } from "lucide-react";
import type { Chunk } from "@/lib/api";
import { date, pageLabel } from "@/lib/format";
import { Badge, cx } from "./ui";

/** A clause shown as an excerpt of its source document, with provenance and a link to it in context. */
export function ClauseExcerpt({
  chunk,
  quote,
  marker,
  tone = "neutral",
  compact,
  children,
}: {
  chunk: Chunk;
  quote?: string;
  marker?: string;
  tone?: "neutral" | "contra" | "review" | "ok";
  compact?: boolean;
  children?: React.ReactNode;
}) {
  const bar = { neutral: "border-rule", contra: "border-contra", review: "border-review", ok: "border-ok" }[tone];
  const body = chunk.text.replace(/^\d+(?:\.\d+)+\s+/, "");
  return (
    <figure className={cx("rounded-md border-l-[3px] bg-surface-2/60 pl-4 pr-3", bar, compact ? "py-2.5" : "py-3.5")}>
      <figcaption className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[0.8rem] text-ink-3">
        {marker && <span className="font-semibold text-ink">{marker}</span>}
        <Link href={`/evidence?chunk=${chunk.id}`} className="font-medium text-ink hover:text-accent hover:underline underline-offset-2">
          {chunk.doc_code ?? chunk.doc_title} v{chunk.version}
          {chunk.clause_id && <> §{chunk.clause_id}</>}
        </Link>
        <span>{chunk.section_title}</span>
        <span aria-hidden>/</span>
        <span>{pageLabel(chunk)}</span>
        {!chunk.is_latest && <Badge tone="review">Superseded version</Badge>}
        {chunk.injection_flags.length > 0 && (
          <Badge tone="contra">
            <ShieldAlert className="size-3" aria-hidden /> Untrusted text
          </Badge>
        )}
      </figcaption>
      <blockquote className="doc-text text-ink">
        {quote ? <QuoteInContext text={body} quote={quote} /> : body}
      </blockquote>
      {!compact && (
        <p className="mt-1.5 text-xs text-ink-3">
          {chunk.doc_title}, effective {date(chunk.effective_date)}
        </p>
      )}
      {children}
    </figure>
  );
}

function QuoteInContext({ text, quote }: { text: string; quote: string }) {
  const i = text.toLowerCase().indexOf(quote.toLowerCase().replace(/^"|"$/g, ""));
  // Highlight only when the quotation is part of a longer clause.
  if (i < 0 || quote.length >= text.length * 0.9) return <>{text}</>;
  const end = i + quote.length;
  return (
    <>
      {text.slice(0, i)}
      <mark className="rounded-sm bg-accent-soft px-0.5 text-ink">{text.slice(i, end)}</mark>
      {text.slice(end)}
    </>
  );
}
