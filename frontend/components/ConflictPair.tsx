import type { Conflict } from "@/lib/api";
import { humanize } from "@/lib/format";
import { ClauseExcerpt } from "./Clause";
import { Badge } from "./ui";

export function SeverityBadge({ severity }: { severity: Conflict["severity"] }) {
  return severity === "contradiction" ? <Badge tone="contra">Contradiction</Badge> : <Badge tone="review">Needs human review</Badge>;
}

/** Two rules side by side with the reasons they collide. */
export function ConflictPair({ conflict, compact }: { conflict: Conflict; compact?: boolean }) {
  const tone = conflict.severity === "contradiction" ? "contra" : "review";
  const newer = conflict.newer_rule_id;
  return (
    <article className="rounded-lg border border-rule bg-surface p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <SeverityBadge severity={conflict.severity} />
        <span className="text-sm font-medium text-ink">{humanize(conflict.topic)}</span>
        <span className="text-sm text-ink-3">{humanize(conflict.conflict_type)}</span>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {[conflict.rule_a, conflict.rule_b].map((r) => (
          <ClauseExcerpt key={r.rule_id} chunk={r.chunk} quote={r.sentence} tone={tone} compact={compact}>
            {newer === r.rule_id && <p className="mt-1.5 text-xs font-medium text-ink-2">Newer of the two by effective date</p>}
          </ClauseExcerpt>
        ))}
      </div>
      {!compact && (
        <div className="mt-4 space-y-1.5 text-sm text-ink-2">
          <ul className="list-disc space-y-1 pl-5">
            {conflict.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          {conflict.precedence_note && <p className="pt-1 text-ink-3">{conflict.precedence_note}</p>}
        </div>
      )}
    </article>
  );
}
