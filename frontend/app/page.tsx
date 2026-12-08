"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Search } from "lucide-react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ConflictPair } from "@/components/ConflictPair";
import { Button, EmptyState, ErrorState, Loading, PageHeader, Panel, TextLink } from "@/components/ui";
import { api } from "@/lib/api";
import { humanize, pct } from "@/lib/format";
import { useApi } from "@/lib/useApi";

export default function Overview() {
  const stats = useApi(api.stats);
  const conflicts = useApi(() => api.conflicts());
  const evaluation = useApi(api.evaluation);
  const router = useRouter();
  const [q, setQ] = useState("");

  const s = stats.data;
  const contradictions = (conflicts.data ?? []).filter((c) => c.severity === "contradiction");
  const review = (conflicts.data ?? []).length - contradictions.length;
  const hybrid = evaluation.data?.retrieval?.hybrid?.all;
  const answers = evaluation.data?.answers?.test;

  return (
    <>
      <PageHeader
        title="Policy library overview"
        description="What the current documents say, where they disagree, and how reliably the system finds the evidence."
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (q.trim()) router.push(`/assistant?q=${encodeURIComponent(q.trim())}`);
        }}
        className="mb-7 flex gap-2"
      >
        <label htmlFor="overview-q" className="sr-only">Ask a question about the policies</label>
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" aria-hidden />
          <input
            id="overview-q"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Ask a question, for example: How often must passwords be changed?"
            className="w-full rounded-md border border-rule bg-surface py-2.5 pl-9 pr-3 text-[0.95rem] placeholder:text-ink-3"
          />
        </div>
        <Button variant="primary" type="submit">Ask</Button>
      </form>

      {stats.error && <ErrorState message={stats.error} onRetry={stats.reload} />}
      {s && (
        <p className="mb-7 max-w-4xl text-[1.05rem] leading-relaxed text-ink-2">
          The library holds <strong className="text-ink">{s.current_documents} current documents</strong>
          {s.superseded_versions > 0 && <> and {s.superseded_versions} superseded version{s.superseded_versions > 1 ? "s" : ""}</>}, split into{" "}
          <strong className="text-ink">{s.chunks} clauses</strong> across {s.pages} pages. From these, {s.rules} normative rules were extracted.{" "}
          {contradictions.length + review > 0 ? (
            <>
              Comparing them found <strong className="text-contra">{contradictions.length} contradictions</strong> and{" "}
              <strong className="text-review">{review} conflicts that need a person to decide</strong>.
            </>
          ) : (
            <>No conflicts were found between current documents.</>
          )}
          {s.injection_flagged_chunks > 0 && <> {s.injection_flagged_chunks} passage contains instruction-like text and is excluded from answers.</>}
        </p>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_340px]">
        <Panel
          title="Contradictions to resolve"
          description="Rules in different current documents that cannot both be followed as written."
          actions={<TextLink href="/conflicts">All conflicts</TextLink>}
          bodyClassName="space-y-3"
        >
          {conflicts.loading && <Loading label="Comparing rules" />}
          {conflicts.error && <ErrorState message={conflicts.error} onRetry={conflicts.reload} />}
          {conflicts.data && contradictions.length === 0 && <EmptyState title="No contradictions found" />}
          {contradictions.slice(0, 3).map((c) => (
            <ConflictPair key={c.id} conflict={c} compact />
          ))}
        </Panel>

        <div className="space-y-6">
          <Panel title="Current documents by type">
            {s ? (
              <div className="h-48" aria-label="Bar chart of current documents by type">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={Object.entries(s.doc_types).map(([k, v]) => ({ type: humanize(k), count: v }))} layout="vertical" margin={{ left: 8, right: 16 }}>
                    <XAxis type="number" allowDecimals={false} tick={{ fill: "var(--ink-3)", fontSize: 12 }} stroke="var(--rule)" />
                    <YAxis type="category" dataKey="type" width={80} tick={{ fill: "var(--ink-2)", fontSize: 12 }} stroke="var(--rule)" />
                    <Tooltip cursor={{ fill: "var(--surface-2)" }} contentStyle={{ background: "var(--surface)", border: "1px solid var(--rule)", borderRadius: 6, color: "var(--ink)" }} />
                    <Bar dataKey="count" fill="var(--accent)" radius={[0, 3, 3, 0]} barSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <Loading />
            )}
          </Panel>

          <Panel title="Measured quality" description="From the latest benchmark run on the synthetic test set." actions={<TextLink href="/evaluation">Details</TextLink>}>
            {evaluation.error && <p className="text-sm text-ink-3">No benchmark report yet. Run scripts/run_evaluation.py to create one.</p>}
            {hybrid && answers && (
              <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-sm">
                <dt className="text-ink-2">Hybrid retrieval, MRR</dt>
                <dd className="text-right font-medium tabular-nums">{hybrid.mrr.toFixed(2)}</dd>
                <dt className="text-ink-2">Recall@5</dt>
                <dd className="text-right font-medium tabular-nums">{pct(hybrid["recall@5"])}</dd>
                <dt className="text-ink-2">Correct abstentions (test)</dt>
                <dd className="text-right font-medium tabular-nums">{pct(answers.abstention_accuracy)}</dd>
                <dt className="text-ink-2">Citation precision (test)</dt>
                <dd className="text-right font-medium tabular-nums">{pct(answers.citation_precision)}</dd>
                <dt className="col-span-2 pt-1 text-xs text-ink-3">
                  {hybrid.n} answerable questions. Small synthetic sets: read as indicative, not as real-world accuracy.
                </dt>
              </dl>
            )}
          </Panel>

          <p className="text-sm text-ink-3">
            The demo library describes Quillon Systems Inc., a fictional company. Every document is synthetic. <Link href="/documents" className="text-accent hover:underline">Manage documents</Link>
          </p>
        </div>
      </div>
    </>
  );
}
