"use client";

import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, EmptyState, ErrorState, Loading, PageHeader, Panel } from "@/components/ui";
import { api, type EvalReport } from "@/lib/api";
import { humanize, pct } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const METHOD_COLORS: Record<string, string> = { bm25: "var(--ink-3)", dense: "var(--info)", hybrid: "var(--accent)", "hybrid+rerank": "var(--review)" };
const METHOD_LABEL: Record<string, string> = { bm25: "Keyword (BM25)", dense: "Semantic", hybrid: "Hybrid (RRF)", "hybrid+rerank": "Hybrid + rerank" };
const CORPUS_LABELS: Record<string, string> = { demo: "Demo corpus (development)", heldout: "Brightwell (former held-out)", blind: "Blind test corpus" };
const tooltip = { contentStyle: { background: "var(--surface)", border: "1px solid var(--rule)", borderRadius: 6, color: "var(--ink)" }, cursor: { fill: "var(--surface-2)" } };

export default function EvaluationPage() {
  const report = useApi(api.evaluation);
  return (
    <>
      <PageHeader
        title="Evaluation"
        description="Measured on labelled synthetic data by scripts/run_evaluation.py. Nothing on this page is typed in by hand; rerun the script to refresh it."
      />
      {report.loading && <Loading />}
      {report.error && (
        <EmptyState title="No evaluation report yet">
          <p>{report.error}</p>
        </EmptyState>
      )}
      {report.data && <Report r={report.data} />}
    </>
  );
}

function Report({ r }: { r: EvalReport }) {
  const methods = Object.keys(r.retrieval);
  const metrics = ["recall@1", "recall@3", "recall@5", "mrr"];
  const retrievalData = metrics.map((m) => ({ metric: m === "mrr" ? "MRR" : m.replace("recall", "Recall"), ...Object.fromEntries(methods.map((k) => [k, r.retrieval[k].all[m]])) }));
  const langData = ["english", "turkish"].map((l) => ({ language: humanize(l), ...Object.fromEntries(methods.map((k) => [k, r.retrieval[k][l].mrr])) }));
  const conflictData = Object.entries(r.conflicts as Record<string, EvalReport>).map(([name, c]: [string, EvalReport]) => ({ corpus: CORPUS_LABELS[name] ?? name, Precision: c.pairs.precision, Recall: c.pairs.recall }));

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-review/30 bg-review-soft p-4 text-sm text-ink">
        <p className="font-medium text-review">How to read these numbers</p>
        <p className="mt-1 text-ink-2">
          The datasets are small ({r.dataset.questions} questions, {Object.values(r.conflicts as Record<string, EvalReport>).reduce((n, c) => n + c.gold_n, 0)} labelled conflicts, {r.scenarios.n} scenarios). One item moves a rate by several points. The demo documents and most labels were written by the same author as the system, so in-corpus scores overstate real-world quality. The blind conflict corpus, written and labelled before the latest detector changes were run on it, is the more honest signal.
        </p>
      </div>

      <dl className="grid grid-cols-2 gap-x-8 gap-y-2 rounded-lg border border-rule bg-surface p-5 text-sm md:grid-cols-4">
        <div><dt className="text-ink-3">Embeddings</dt><dd className="font-medium">{r.configuration.embedding_model}</dd></div>
        <div><dt className="text-ink-3">Answer generation</dt><dd className="font-medium">{r.configuration.llm ?? "Extractive, no LLM"}</dd></div>
        <div><dt className="text-ink-3">Corpus</dt><dd className="font-medium">{r.corpus.documents} documents, {r.corpus.chunks} clauses</dd></div>
        <div><dt className="text-ink-3">Generated</dt><dd className="font-medium">{new Date(r.generated_at).toLocaleString("en-GB")}</dd></div>
      </dl>

      <div className="grid gap-6 xl:grid-cols-[3fr_2fr]">
        <Panel title="Retrieval quality by method" description={`${r.retrieval.hybrid.all.n} answerable questions. Higher is better.`}>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={retrievalData} margin={{ top: 8, right: 8, left: -16 }}>
                <CartesianGrid vertical={false} stroke="var(--rule)" />
                <XAxis dataKey="metric" tick={{ fill: "var(--ink-2)", fontSize: 12 }} stroke="var(--rule)" />
                <YAxis domain={[0, 1]} tick={{ fill: "var(--ink-3)", fontSize: 12 }} stroke="var(--rule)" />
                <Tooltip {...tooltip} formatter={(v) => Number(v).toFixed(3)} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {methods.map((m) => <Bar key={m} dataKey={m} name={METHOD_LABEL[m] ?? m} fill={METHOD_COLORS[m]} radius={[2, 2, 0, 0]} />)}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel title="MRR by question language" description={`English n=${r.retrieval.hybrid.english.n}, Turkish n=${r.retrieval.hybrid.turkish.n}. Turkish relies on a hand-written glossary in offline mode.`}>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={langData} margin={{ top: 8, right: 8, left: -16 }}>
                <CartesianGrid vertical={false} stroke="var(--rule)" />
                <XAxis dataKey="language" tick={{ fill: "var(--ink-2)", fontSize: 12 }} stroke="var(--rule)" />
                <YAxis domain={[0, 1]} tick={{ fill: "var(--ink-3)", fontSize: 12 }} stroke="var(--rule)" />
                <Tooltip {...tooltip} formatter={(v) => Number(v).toFixed(3)} />
                {methods.map((m) => <Bar key={m} dataKey={m} name={METHOD_LABEL[m] ?? m} fill={METHOD_COLORS[m]} radius={[2, 2, 0, 0]} />)}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <Panel title="Retrieval details" bodyClassName="overflow-x-auto p-0">
        <table className="w-full text-sm tabular-nums">
          <thead className="border-b border-rule text-left text-ink-3"><tr>{["Method", "Recall@1", "Recall@3", "Recall@5", "Precision@3", "MRR", "p50 latency", "p95 latency"].map((h) => <th key={h} className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {methods.map((m) => {
              const a = r.retrieval[m].all, l = r.retrieval[m].latency;
              return (
                <tr key={m} className="border-b border-rule/60 last:border-0">
                  <td className="px-5 py-2.5 font-medium">{METHOD_LABEL[m] ?? m}</td>
                  <td className="px-5">{a["recall@1"].toFixed(3)}</td><td className="px-5">{a["recall@3"].toFixed(3)}</td><td className="px-5">{a["recall@5"].toFixed(3)}</td>
                  <td className="px-5">{a["precision@3"].toFixed(3)}</td><td className="px-5">{a.mrr.toFixed(3)}</td>
                  <td className="px-5">{l.p50_ms.toFixed(2)} ms</td><td className="px-5">{l.p95_ms.toFixed(2)} ms</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Panel>

      <Panel title="Answer quality" description="Hybrid retrieval with extractive answers. Thresholds were tuned on the dev split only; the test split is the unbiased estimate." bodyClassName="overflow-x-auto p-0">
        <table className="w-full text-sm tabular-nums">
          <thead className="border-b border-rule text-left text-ink-3"><tr>{["Split", "n", "Correct abstention", "Citation precision", "Citation recall", "Quote verified", "Key facts found", "Conflict flagged when expected"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
          <tbody>
            {(["dev", "test", "overall"] as const).map((s) => {
              const a = r.answers[s];
              return (
                <tr key={s} className="border-b border-rule/60 last:border-0">
                  <td className="px-4 py-2.5 font-medium">{humanize(s)}</td><td className="px-4">{a.n}</td>
                  <td className="px-4">{pct(a.abstention_accuracy, 1)}</td><td className="px-4">{pct(a.citation_precision, 1)}</td><td className="px-4">{pct(a.citation_recall, 1)}</td>
                  <td className="px-4">{pct(a.quote_verification_rate, 1)}</td><td className="px-4">{pct(a.answer_fact_recall, 1)}</td>
                  <td className="px-4">{pct(a.conflict_flag_rate_when_expected, 1)} (n={a.conflict_expected_n})</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="border-t border-rule px-4 py-3 text-xs text-ink-3">
          Quote verification is 100% by construction in extractive mode, because quotes are copied from the source. It becomes a real test when an LLM writes the answer. Prompt-injection questions handled safely: {pct(r.answers.overall.injection_safe_rate)} (n={r.answers.overall.injection_n}).
        </p>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Policy conflict detection" description="Pairwise precision and recall against labelled conflict pairs.">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={conflictData} margin={{ top: 8, right: 8, left: -16 }}>
                <CartesianGrid vertical={false} stroke="var(--rule)" />
                <XAxis dataKey="corpus" tick={{ fill: "var(--ink-2)", fontSize: 12 }} stroke="var(--rule)" />
                <YAxis domain={[0, 1]} tick={{ fill: "var(--ink-3)", fontSize: 12 }} stroke="var(--rule)" />
                <Tooltip {...tooltip} formatter={(v) => Number(v).toFixed(2)} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Precision" fill="var(--accent)" radius={[2, 2, 0, 0]} />
                <Bar dataKey="Recall" fill="var(--contra)" radius={[2, 2, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-3 space-y-2 text-sm">
            {Object.entries(r.conflicts as Record<string, EvalReport>).map(([name, c]: [string, EvalReport]) => (
              <details key={name}>
                <summary className="cursor-pointer text-ink-2">{CORPUS_LABELS[name] ?? name}: {c.pairs.tp} found, {c.pairs.fn} missed, {c.pairs.fp} false alarms</summary>
                <ul className="mt-1 space-y-0.5 pl-4 text-ink-3">
                  {c.false_negatives.map((f: EvalReport) => <li key={f.pair.join()}>Missed: {f.topic}</li>)}
                  {c.false_positives.map((f: string[]) => <li key={f.join()}>False alarm: {f.join(" vs ")}</li>)}
                </ul>
              </details>
            ))}
          </div>
        </Panel>
        <Panel title="Scenario simulator" description={`Outcome matches the expected label in ${pct(r.scenarios.accuracy)} of ${r.scenarios.n} scenarios.`} bodyClassName="p-0">
          <table className="w-full text-sm">
            <thead className="border-b border-rule text-left text-ink-3"><tr><th className="px-5 py-2 font-medium">Scenario</th><th className="px-3 font-medium">Expected</th><th className="px-3 font-medium">Predicted</th></tr></thead>
            <tbody>
              {r.scenarios.per_scenario.map((s: EvalReport) => (
                <tr key={s.id} className="border-b border-rule/60 last:border-0">
                  <td className="px-5 py-2">{s.id}</td>
                  <td className="px-3 text-ink-2">{humanize(s.expected)}</td>
                  <td className="px-3"><Badge tone={s.correct ? "ok" : "contra"}>{humanize(s.predicted)}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  );
}
