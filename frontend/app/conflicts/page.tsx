"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { ConflictPair } from "@/components/ConflictPair";
import { Badge, EmptyState, ErrorState, Loading, PageHeader, Segmented, cx } from "@/components/ui";
import { api, type ClauseChange, type VersionComparison } from "@/lib/api";
import { date, humanize } from "@/lib/format";
import { useApi } from "@/lib/useApi";

export default function ConflictsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ConflictsInner />
    </Suspense>
  );
}

function ConflictsInner() {
  const params = useSearchParams();
  const [tab, setTab] = useState<"conflicts" | "versions">(params.get("view") === "versions" ? "versions" : "conflicts");
  return (
    <>
      <PageHeader
        title="Conflicts and versions"
        description="Rules that disagree across documents, and what changed between versions of the same document. Findings support a policy owner's review; they do not decide which rule is valid."
        actions={<Segmented label="View" value={tab} onChange={setTab} options={[{ value: "conflicts", label: "Conflicts" }, { value: "versions", label: "Version comparison" }]} />}
      />
      {tab === "conflicts" ? <ConflictList /> : <VersionCompare />}
    </>
  );
}

function ConflictList() {
  const [includeOld, setIncludeOld] = useState(false);
  const [severity, setSeverity] = useState<"all" | "contradiction" | "needs_review">("all");
  const [topic, setTopic] = useState("all");
  const conflicts = useApi(() => api.conflicts(includeOld), [includeOld]);
  const topics = useMemo(() => Array.from(new Set((conflicts.data ?? []).map((c) => c.topic))).sort(), [conflicts.data]);
  const shown = (conflicts.data ?? []).filter((c) => (severity === "all" || c.severity === severity) && (topic === "all" || c.topic === topic));
  const count = (s: string) => (conflicts.data ?? []).filter((c) => c.severity === s).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label="Severity"
          value={severity}
          onChange={setSeverity}
          options={[
            { value: "all", label: `All (${conflicts.data?.length ?? 0})` },
            { value: "contradiction", label: `Contradictions (${count("contradiction")})` },
            { value: "needs_review", label: `Needs review (${count("needs_review")})` },
          ]}
        />
        <label className="flex items-center gap-2 text-sm text-ink-2">
          Topic
          <select value={topic} onChange={(e) => setTopic(e.target.value)} className="rounded-md border border-rule bg-surface px-2 py-1.5">
            <option value="all">All topics</option>
            {topics.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm text-ink-2">
          <input type="checkbox" checked={includeOld} onChange={(e) => setIncludeOld(e.target.checked)} className="accent-[var(--accent)]" />
          Also compare superseded versions
        </label>
      </div>
      <p className="max-w-3xl text-sm text-ink-3">
        A contradiction means following one rule as written can break the other. Needs review means the rules collide, but a condition, exception or narrower scope may reconcile them. Detection is rule-based and misses differently worded conflicts; see the evaluation page for measured recall.
      </p>
      {conflicts.loading && <Loading label="Comparing rules" />}
      {conflicts.error && <ErrorState message={conflicts.error} onRetry={conflicts.reload} />}
      {conflicts.data && shown.length === 0 && <EmptyState title="No conflicts match these filters" />}
      <div className="space-y-3">
        {shown.map((c) => <ConflictPair key={c.id} conflict={c} />)}
      </div>
    </div>
  );
}

function VersionCompare() {
  const families = useApi(api.versions);
  const multi = (families.data ?? []).filter((f) => f.versions.length > 1);
  const [code, setCode] = useState<string | null>(null);
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [cmp, setCmp] = useState<VersionComparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showUnchanged, setShowUnchanged] = useState(false);

  useEffect(() => {
    if (!code && multi.length) setCode(multi[0].doc_code);
  }, [multi, code]);
  const family = multi.find((f) => f.doc_code === code);
  useEffect(() => {
    if (family) {
      setFrom(family.versions[family.versions.length - 2].document_id);
      setTo(family.versions[family.versions.length - 1].document_id);
    }
  }, [family]);
  useEffect(() => {
    if (from && to && from !== to) {
      setError(null);
      api.compare(from, to).then(setCmp).catch((e: Error) => setError(e.message));
    }
  }, [from, to]);

  if (families.loading) return <Loading />;
  if (families.error) return <ErrorState message={families.error} />;
  if (!multi.length) return <EmptyState title="No document has more than one version">Upload a new version of a document (same document ID, higher version number) to compare them.</EmptyState>;

  const changes = (cmp?.changes ?? []).filter((c) => showUnchanged || (c.kind !== "unchanged" && c.kind !== "renumbered"));
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="flex flex-col gap-1">Document
          <select value={code ?? ""} onChange={(e) => setCode(e.target.value)} className="rounded-md border border-rule bg-surface px-2 py-1.5">
            {multi.map((f) => <option key={f.doc_code} value={f.doc_code}>{f.doc_code}: {f.title}</option>)}
          </select>
        </label>
        {family && (["from", "to"] as const).map((side) => (
          <label key={side} className="flex flex-col gap-1">{side === "from" ? "Older version" : "Newer version"}
            <select value={(side === "from" ? from : to) ?? ""} onChange={(e) => (side === "from" ? setFrom : setTo)(e.target.value)} className="rounded-md border border-rule bg-surface px-2 py-1.5">
              {family.versions.map((v) => <option key={v.document_id} value={v.document_id}>v{v.version} ({date(v.effective_date)})</option>)}
            </select>
          </label>
        ))}
        <label className="flex items-center gap-2 pb-1.5 text-ink-2">
          <input type="checkbox" checked={showUnchanged} onChange={(e) => setShowUnchanged(e.target.checked)} className="accent-[var(--accent)]" /> Show unchanged clauses
        </label>
      </div>
      {error && <ErrorState message={error} />}
      {cmp && (
        <>
          <p className="flex flex-wrap gap-2 text-sm">
            {(["modified", "added", "removed", "renumbered", "unchanged"] as const).map((k) => (
              <Badge key={k} tone={k === "modified" ? "review" : k === "added" ? "ok" : k === "removed" ? "contra" : "neutral"}>
                {cmp.summary[k] ?? 0} {k}
              </Badge>
            ))}
          </p>
          <ol className="space-y-2">
            {changes.map((c, i) => <ChangeRow key={i} change={c} />)}
          </ol>
        </>
      )}
    </div>
  );
}

function ChangeRow({ change: c }: { change: ClauseChange }) {
  const tone = { modified: "review", added: "ok", removed: "contra", renumbered: "neutral", unchanged: "neutral" }[c.kind] as "review";
  const ids = `${c.old?.clause_id ? `§${c.old.clause_id}` : ""}${c.old && c.new && c.old.clause_id !== c.new.clause_id ? " → " : ""}${c.new && c.new.clause_id !== c.old?.clause_id ? `§${c.new.clause_id}` : ""}`;
  return (
    <li className="rounded-lg border border-rule bg-surface p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={tone}>{humanize(c.kind)}</Badge>
        <span className="font-medium">{ids}</span>
        <span className="text-ink-3">{(c.new ?? c.old)?.section_title}</span>
      </div>
      {c.kind === "modified" ? (
        <p className="doc-text">
          {c.diff.map((d, i) => (
            <span key={i} className={cx(d.op === "insert" && "rounded-sm bg-ok-soft text-ok", d.op === "delete" && "rounded-sm bg-contra-soft text-contra line-through")}>
              {d.op === "insert" && <span className="sr-only">Added: </span>}
              {d.op === "delete" && <span className="sr-only">Removed: </span>}
              {d.text}{" "}
            </span>
          ))}
        </p>
      ) : (
        <p className={cx("doc-text", c.kind === "removed" ? "text-contra line-through" : "text-ink-2")}>{(c.new ?? c.old)?.text.replace(/^\d+(?:\.\d+)+\s+/, "")}</p>
      )}
      {c.notes.length > 0 && <ul className="mt-2 space-y-0.5 text-sm text-ink-2">{c.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </li>
  );
}
