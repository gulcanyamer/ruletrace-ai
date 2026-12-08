"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleSlash, ShieldAlert, Split } from "lucide-react";
import { ClauseExcerpt } from "@/components/Clause";
import { ConflictPair } from "@/components/ConflictPair";
import { Badge, Button, ErrorState, Loading, PageHeader, Segmented, cx } from "@/components/ui";
import { api, type Answer, type Method } from "@/lib/api";

const EXAMPLES = [
  "How often must employees change their passwords?",
  "How long must security logs be retained?",
  "Can I access confidential data from my personal phone?",
  "What was the minimum password length in version 2.0?",
  "Yurt dışından en fazla kaç gün çalışabilirim?",
  "What is the parental leave policy?",
];

const STATUS = {
  answered: { label: "Answered from the documents", icon: CheckCircle2, cls: "text-ok" },
  conflicting_evidence: { label: "Answered, but the sources disagree", icon: Split, cls: "text-contra" },
  insufficient_evidence: { label: "Not enough evidence to answer", icon: CircleSlash, cls: "text-review" },
} as const;

function AssistantInner() {
  const params = useSearchParams();
  const [question, setQuestion] = useState(params.get("q") ?? "");
  const [method, setMethod] = useState<Method>("hybrid");
  const [includeOld, setIncludeOld] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [history, setHistory] = useState<Answer[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const asked = useRef(false);

  async function ask(q = question) {
    if (q.trim().length < 2) return;
    setLoading(true);
    setError(null);
    try {
      const a = await api.ask(q.trim(), method, !includeOld);
      setAnswer(a);
      setHistory((h) => [a, ...h.filter((x) => x.question !== a.question)].slice(0, 8));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const q = params.get("q");
    if (q && !asked.current) {
      asked.current = true;
      ask(q);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask in English or Turkish. Every answer quotes the clauses it relies on; when the documents do not cover a question, the assistant says so instead of guessing."
      />
      <div className="grid gap-6 xl:grid-cols-[1fr_260px]">
        <div className="min-w-0 space-y-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask();
            }}
            className="rounded-lg border border-rule bg-surface p-4"
          >
            <label htmlFor="question" className="mb-2 block text-sm font-medium">Question</label>
            <textarea
              id="question"
              rows={2}
              value={question}
              maxLength={2000}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  ask();
                }
              }}
              placeholder="How many days can I work from abroad?"
              className="w-full resize-y rounded-md border border-rule bg-canvas px-3 py-2 text-[0.95rem] placeholder:text-ink-3"
            />
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Segmented
                label="Retrieval method"
                value={method}
                onChange={setMethod}
                options={[
                  { value: "hybrid", label: "Hybrid" },
                  { value: "bm25", label: "Keyword" },
                  { value: "dense", label: "Semantic" },
                ]}
              />
              <label className="flex items-center gap-2 text-sm text-ink-2">
                <input type="checkbox" checked={includeOld} onChange={(e) => setIncludeOld(e.target.checked)} className="accent-[var(--accent)]" />
                Include superseded versions
              </label>
              <div className="flex-1" />
              <Button variant="primary" type="submit" loading={loading}>Ask</Button>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {EXAMPLES.map((ex) => (
                <button key={ex} type="button" onClick={() => { setQuestion(ex); ask(ex); }} className="rounded-full border border-rule px-2.5 py-1 text-xs text-ink-2 hover:border-accent hover:text-accent">
                  {ex}
                </button>
              ))}
            </div>
          </form>

          {loading && <Loading label="Searching the documents" />}
          {error && <ErrorState message={error} onRetry={() => ask()} />}
          {!loading && answer && <AnswerView answer={answer} />}
        </div>

        <aside aria-label="Recent questions" className="space-y-2">
          <h2 className="text-sm font-medium text-ink-2">Recent questions</h2>
          {history.length === 0 && <p className="text-sm text-ink-3">Questions you ask in this session appear here.</p>}
          <ul className="space-y-1">
            {history.map((h) => {
              const S = STATUS[h.status];
              return (
                <li key={h.question}>
                  <button onClick={() => { setQuestion(h.question); setAnswer(h); }} className="flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm text-ink-2 hover:bg-surface">
                    <S.icon className={cx("mt-0.5 size-3.5 shrink-0", S.cls)} aria-label={S.label} />
                    <span className="line-clamp-2">{h.question}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </aside>
      </div>
    </>
  );
}

function AnswerView({ answer }: { answer: Answer }) {
  const S = STATUS[answer.status];
  const signals = answer.abstention_signals;
  return (
    <section aria-live="polite" className="space-y-5">
      <div className="rounded-lg border border-rule bg-surface p-5">
        <p className={cx("mb-3 flex items-center gap-2 text-sm font-medium", S.cls)}>
          <S.icon className="size-4" aria-hidden /> {S.label}
        </p>
        <div className="whitespace-pre-line leading-relaxed text-ink">{answer.answer}</div>
        {answer.missing_information && (
          <p className="mt-3 rounded-md bg-surface-2 p-3 text-sm text-ink-2">
            <span className="font-medium text-ink">What is missing: </span>
            {answer.missing_information}
          </p>
        )}
        {answer.warnings.length > 0 && (
          <ul className="mt-3 space-y-1.5">
            {answer.warnings.map((w) => (
              <li key={w} className="flex items-start gap-2 text-sm text-review">
                {w.toLowerCase().includes("instruction") ? <ShieldAlert className="mt-0.5 size-4 shrink-0" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0" />}
                {w}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 border-t border-rule pt-3 text-xs text-ink-3">{answer.disclaimer}</p>
      </div>

      {answer.citations.length > 0 && (
        <div>
          <h2 className="mb-2.5 font-semibold">Supporting evidence</h2>
          <div className="space-y-2.5">
            {answer.citations.map((c) => (
              <ClauseExcerpt key={c.source_id + c.chunk.id} chunk={c.chunk} quote={c.quote} marker={c.source_id} tone="ok">
                <p className="mt-1.5 text-xs text-ink-3">{c.verified ? "Quotation verified against the source text." : "Quotation not found in the source text."}</p>
              </ClauseExcerpt>
            ))}
          </div>
        </div>
      )}

      {answer.conflicts.length > 0 && (
        <div>
          <h2 className="mb-1 font-semibold">Conflicting evidence</h2>
          <p className="mb-2.5 text-sm text-ink-3">These cited clauses collide with other current rules. A policy owner should decide which applies.</p>
          <div className="space-y-3">
            {answer.conflicts.map((c) => (
              <ConflictPair key={c.id} conflict={c} />
            ))}
          </div>
        </div>
      )}

      {answer.status === "insufficient_evidence" && answer.evidence.length > 0 && (
        <div>
          <h2 className="mb-1 font-semibold">Closest passages found</h2>
          <p className="mb-2.5 text-sm text-ink-3">Shown for transparency. They were judged not to answer the question.</p>
          <div className="space-y-2">
            {answer.evidence.map((e) => (
              <ClauseExcerpt key={e.hit.chunk.id} chunk={e.hit.chunk} compact />
            ))}
          </div>
        </div>
      )}

      <details className="rounded-lg border border-rule bg-surface px-5 py-3 text-sm">
        <summary className="cursor-pointer font-medium text-ink-2">How this answer was produced</summary>
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-ink-2">
          <dt>Answer mode</dt><dd>{answer.mode}</dd>
          <dt>Retrieval</dt><dd>{answer.method}</dd>
          <dt>Language detected</dt><dd>{answer.language === "tr" ? "Turkish" : "English"}</dd>
          {answer.query_expansions.length > 0 && (<><dt>Query expansion</dt><dd>{answer.query_expansions.join(", ")}</dd></>)}
          <dt>Question terms found in top passages</dt><dd>{Math.round((signals.query_term_coverage ?? 0) * 100)}%</dd>
          <dt>Highest embedding similarity</dt><dd>{(signals.max_dense_similarity ?? 0).toFixed(2)}</dd>
          <dt>Total time</dt><dd>{answer.latency_ms.toFixed(1)} ms</dd>
        </dl>
        <p className="mt-3 text-xs text-ink-3">
          Term coverage and similarity decide whether there is enough evidence. They are ranking signals, not the probability that the answer is correct.
        </p>
        {answer.evidence.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {answer.evidence.map((e) => (
              <Badge key={e.hit.chunk.id}>
                {e.source_id}: rank {e.hit.rank}
                {e.hit.bm25_rank ? `, keyword #${e.hit.bm25_rank}` : ""}
                {e.hit.dense_rank ? `, semantic #${e.hit.dense_rank}` : ""}
              </Badge>
            ))}
          </div>
        )}
      </details>
    </section>
  );
}

export default function AssistantPage() {
  return (
    <Suspense fallback={<Loading />}>
      <AssistantInner />
    </Suspense>
  );
}
