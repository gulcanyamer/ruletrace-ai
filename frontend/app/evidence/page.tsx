"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { Badge, Button, EmptyState, ErrorState, Loading, PageHeader, Panel, Segmented, cx } from "@/components/ui";
import { api, type Chunk, type DocDetail, type Method, type SearchResponse } from "@/lib/api";
import { date, pageLabel } from "@/lib/format";

function EvidenceInner() {
  const params = useSearchParams();
  const router = useRouter();
  const chunkId = params.get("chunk");
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<Method | "compare">("compare");
  const [results, setResults] = useState<Record<string, SearchResponse>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search() {
    if (query.trim().length < 2) return;
    setLoading(true);
    setError(null);
    try {
      const methods: Method[] = mode === "compare" ? ["bm25", "dense", "hybrid"] : [mode];
      const out = await Promise.all(methods.map((m) => api.search(query.trim(), m, true, 6)));
      setResults(Object.fromEntries(out.map((r) => [r.method, r])));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  const open = (id: string) => router.push(`/evidence?chunk=${id}`, { scroll: false });
  const titles: Record<string, string> = { bm25: "Keyword (BM25)", dense: "Semantic (embeddings)", hybrid: "Hybrid (rank fusion)" };

  return (
    <>
      <PageHeader title="Evidence explorer" description="Search clauses directly, compare how keyword, semantic and hybrid retrieval rank them, and read any clause in the context of its document." />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-4">
          <form onSubmit={(e) => { e.preventDefault(); search(); }} className="flex flex-wrap gap-2">
            <label htmlFor="evidence-q" className="sr-only">Search clauses</label>
            <input id="evidence-q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="incident reporting deadline" className="min-w-0 flex-1 rounded-md border border-rule bg-surface px-3 py-2" />
            <Button variant="primary" type="submit" loading={loading}>Search</Button>
          </form>
          <Segmented label="Retrieval view" value={mode} onChange={setMode} options={[{ value: "compare", label: "Compare all" }, { value: "hybrid", label: "Hybrid" }, { value: "bm25", label: "Keyword" }, { value: "dense", label: "Semantic" }]} />
          {error && <ErrorState message={error} />}
          {Object.keys(results).length === 0 && !loading && <EmptyState title="Search to see ranked clauses">Scores are ranking signals within one method. They are not probabilities and are not comparable across methods.</EmptyState>}
          <div className={cx("grid gap-4", mode === "compare" && "2xl:grid-cols-3")}>
            {Object.values(results).map((r) => (
              <section key={r.method} aria-label={titles[r.method]}>
                <h2 className="mb-2 flex items-baseline justify-between text-sm font-semibold">
                  {titles[r.method]} <span className="font-normal text-ink-3">{r.latency_ms.toFixed(1)} ms</span>
                </h2>
                <ol className="space-y-1.5">
                  {r.hits.map((h) => (
                    <li key={h.chunk.id}>
                      <button onClick={() => open(h.chunk.id)} className={cx("w-full rounded-md border px-3 py-2 text-left text-sm hover:border-accent", chunkId === h.chunk.id ? "border-accent bg-accent-soft/50" : "border-rule bg-surface")}>
                        <span className="flex items-baseline justify-between gap-2">
                          <span className="font-medium">{h.rank}. {h.chunk.citation_label}</span>
                          <span className="text-xs tabular-nums text-ink-3">{h.score.toFixed(3)}</span>
                        </span>
                        <span className="mt-0.5 line-clamp-2 text-ink-2">{h.chunk.text.replace(/^\d+(?:\.\d+)+\s+/, "")}</span>
                      </button>
                    </li>
                  ))}
                  {r.hits.length === 0 && <li className="text-sm text-ink-3">No matching clauses.</li>}
                </ol>
              </section>
            ))}
          </div>
        </div>
        <div className="min-w-0">{chunkId ? <DocumentReader chunkId={chunkId} /> : <EmptyState title="No clause selected">Pick a search result or follow a citation from an answer to read it in its document.</EmptyState>}</div>
      </div>
    </>
  );
}

function DocumentReader({ chunkId }: { chunkId: string }) {
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [target, setTarget] = useState<Chunk | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLLIElement>(null);

  useEffect(() => {
    setError(null);
    api.chunk(chunkId)
      .then(async (c) => {
        setTarget(c);
        if (!doc || doc.id !== c.document_id) setDoc(await api.document(c.document_id));
      })
      .catch((e: Error) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chunkId]);

  useEffect(() => {
    ref.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [doc, target]);

  if (error) return <ErrorState message={error} />;
  if (!doc || !target) return <Loading label="Opening document" />;

  let lastSection: string | null = null;
  let lastPage = 0;
  return (
    <Panel
      className="sticky top-16"
      title={doc.title}
      description={`${doc.doc_code ?? ""} v${doc.version ?? "?"}, effective ${date(doc.effective_date)}${doc.is_latest ? "" : ", superseded"}`}
      actions={
        <a href={api.fileUrl(doc.id, doc.file_format === "pdf" ? target.page_start : undefined)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
          Original {doc.file_format.toUpperCase()} <ExternalLink className="size-3.5" />
        </a>
      }
      bodyClassName="max-h-[70vh] overflow-y-auto"
    >
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-ink-2">
        Showing <strong className="text-ink">§{target.clause_id ?? target.section_title}</strong>, {pageLabel(target)}
        {target.injection_flags.length > 0 && <Badge tone="contra">Instruction-like text: treated as untrusted</Badge>}
      </p>
      <ol className="space-y-1">
        {doc.chunks.map((c) => {
          const header = c.section_title !== lastSection ? c.section_title : null;
          const pageBreak = doc.file_format === "pdf" && c.page_start !== lastPage && lastPage !== 0;
          lastSection = c.section_title;
          lastPage = c.page_start;
          const active = c.id === target.id;
          return (
            <li key={c.id} ref={active ? ref : undefined}>
              {pageBreak && <p className="my-3 border-t border-dashed border-rule pt-1 text-right text-xs text-ink-3">Page {c.page_start}</p>}
              {header && <h3 className="mb-1 mt-4 text-sm font-semibold text-ink">{c.section_number ? `${c.section_number}. ` : ""}{header}</h3>}
              <p className={cx("doc-text rounded px-2 py-1", active ? "highlight-flash bg-accent-soft/70 ring-1 ring-accent/40" : "text-ink-2", c.injection_flags.length > 0 && "line-through decoration-contra/50")}>
                {c.text}
              </p>
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}

export default function EvidencePage() {
  return (
    <Suspense fallback={<Loading />}>
      <EvidenceInner />
    </Suspense>
  );
}
