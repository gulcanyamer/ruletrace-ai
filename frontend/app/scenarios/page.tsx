"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { AlertOctagon, CheckCircle2, CircleHelp, Scale, Split } from "lucide-react";
import { ClauseExcerpt } from "@/components/Clause";
import { ConflictPair } from "@/components/ConflictPair";
import { Badge, Button, ErrorState, Loading, PageHeader, Panel, cx } from "@/components/ui";
import { api, type ScenarioResult } from "@/lib/api";
import { humanize } from "@/lib/format";

const EXAMPLES = [
  "An employee wants to access confidential company files from a personal laptop while working abroad.",
  "A developer wants to paste source code into ChatGPT to debug it.",
  "An employee will work from Spain for 45 days using a company laptop and the corporate VPN, with written approval from the manager and the Information Security Office.",
  "An employee wants to copy restricted customer personal data to a USB flash drive.",
];

const OUTCOME = {
  compliant: { label: "Compliant", icon: CheckCircle2, cls: "text-ok bg-ok-soft" },
  non_compliant: { label: "Non-compliant", icon: AlertOctagon, cls: "text-contra bg-contra-soft" },
  conditionally_compliant: { label: "Conditionally compliant", icon: Scale, cls: "text-info bg-info-soft" },
  insufficient_information: { label: "Insufficient information", icon: CircleHelp, cls: "text-review bg-review-soft" },
  conflicting_policies_human_review: { label: "Conflicting policies, human review required", icon: Split, cls: "text-contra bg-contra-soft" },
} as const;

const STATUS_TONE: Record<string, "contra" | "review" | "ok" | "info" | "neutral"> = {
  violated: "contra",
  requirement_to_verify: "review",
  conditional_permission: "info",
  permitted: "ok",
  satisfied: "ok",
};

export default function ScenariosPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ScenariosInner />
    </Suspense>
  );
}

function ScenariosInner() {
  const params = useSearchParams();
  const [text, setText] = useState(params.get("s") ?? "");
  const started = useRef(false);
  const [result, setResult] = useState<ScenarioResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(s = text) {
    if (s.trim().length < 10) {
      setError("Describe the situation in at least one full sentence.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setResult(await api.scenario(s.trim()));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const s = params.get("s");
    if (s && !started.current) {
      started.current = true;
      run(s);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <PageHeader
        title="Scenario simulator"
        description="Describe a real situation. The simulator finds the rules that apply, checks each one against the facts you gave, and lists what is still unknown."
      />
      <form onSubmit={(e) => { e.preventDefault(); run(); }} className="mb-6 rounded-lg border border-rule bg-surface p-4">
        <label htmlFor="scenario" className="mb-2 block text-sm font-medium">Situation</label>
        <textarea id="scenario" rows={3} value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} placeholder="Who wants to do what, with which device and data, from where?" className="w-full rounded-md border border-rule bg-canvas px-3 py-2" />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {EXAMPLES.map((ex) => (
            <button key={ex} type="button" onClick={() => { setText(ex); run(ex); }} className="max-w-xs truncate rounded-full border border-rule px-2.5 py-1 text-xs text-ink-2 hover:border-accent hover:text-accent" title={ex}>{ex}</button>
          ))}
          <div className="flex-1" />
          <Button variant="primary" type="submit" loading={loading}>Check scenario</Button>
        </div>
      </form>
      {error && <ErrorState message={error} />}
      {loading && <Loading label="Checking policies" />}
      {result && !loading && <ResultView r={result} />}
    </>
  );
}

function ResultView({ r }: { r: ScenarioResult }) {
  const O = OUTCOME[r.outcome];
  const facts = Object.entries(r.facets).filter(([, v]) => v !== null && !(Array.isArray(v) && v.length === 0));
  return (
    <div className="space-y-6">
      <div className={cx("flex items-start gap-3 rounded-lg p-5", O.cls)}>
        <O.icon className="mt-0.5 size-6 shrink-0" aria-hidden />
        <div>
          <p className="text-lg font-semibold">{O.label}</p>
          <p className="mt-0.5 text-ink">{r.summary}</p>
          <p className="mt-2 text-xs text-ink-2">{r.disclaimer}</p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Panel title="Facts understood">
          {facts.length === 0 ? <p className="text-sm text-ink-3">No facts recognised.</p> : (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              {facts.map(([k, v]) => (<><dt key={k} className="text-ink-3">{humanize(k)}</dt><dd key={k + "v"}>{Array.isArray(v) ? v.map(String).map(humanize).join(", ") : typeof v === "boolean" ? (v ? "Yes" : "No") : humanize(String(v))}</dd></>))}
            </dl>
          )}
        </Panel>
        <Panel title="Missing information">
          {r.missing_information.length ? <ul className="list-disc space-y-1 pl-4 text-sm">{r.missing_information.map((m) => <li key={m}>{m}</li>)}</ul> : <p className="text-sm text-ink-3">Nothing missing for the matched rules.</p>}
        </Panel>
        <Panel title="Risk indicators">
          {r.risk_indicators.length ? <ul className="space-y-1 text-sm">{r.risk_indicators.map((m) => <li key={m} className={m.startsWith("High") ? "text-contra" : "text-review"}>{m}</li>)}</ul> : <p className="text-sm text-ink-3">No risk indicators recognised.</p>}
        </Panel>
      </div>

      {r.next_steps.length > 0 && (
        <Panel title="Recommended next steps">
          <ol className="list-decimal space-y-1.5 pl-5 text-sm">{r.next_steps.map((s) => <li key={s}>{s}</li>)}</ol>
        </Panel>
      )}

      {r.assessments.length > 0 && (
        <section>
          <h2 className="mb-2.5 font-semibold">Applicable rules ({r.assessments.length})</h2>
          <div className="grid gap-2.5 lg:grid-cols-2">
            {r.assessments.map((a) => (
              <ClauseExcerpt key={a.rule.rule_id} chunk={a.rule.chunk} quote={a.rule.sentence} compact tone={a.status === "violated" ? "contra" : a.status === "requirement_to_verify" ? "review" : "ok"}>
                <p className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-ink-2">
                  <Badge tone={STATUS_TONE[a.status]}>{humanize(a.status)}</Badge>
                  {a.explanation}
                </p>
              </ClauseExcerpt>
            ))}
          </div>
        </section>
      )}

      {r.conflicts.length > 0 && (
        <section>
          <h2 className="mb-2.5 font-semibold">Policy conflicts affecting this scenario</h2>
          <div className="space-y-3">{r.conflicts.map((c) => <ConflictPair key={c.id} conflict={c} compact />)}</div>
        </section>
      )}
    </div>
  );
}
