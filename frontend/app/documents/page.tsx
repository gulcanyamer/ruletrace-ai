"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ExternalLink, FileUp, RotateCcw, Trash2, X } from "lucide-react";
import { Badge, Button, EmptyState, ErrorState, Loading, PageHeader, Panel, cx } from "@/components/ui";
import { api, type Doc, type UploadResult } from "@/lib/api";
import { bytes, date, humanize } from "@/lib/format";
import { useApi } from "@/lib/useApi";

export default function DocumentsPage() {
  const docs = useApi(api.documents);
  const system = useApi(api.system);
  const readOnly = system.data?.read_only === true;
  const writable = system.data?.read_only === false;
  const [selected, setSelected] = useState<Doc | null>(null);
  const [results, setResults] = useState<UploadResult[] | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function upload(files: File[]) {
    if (!files.length) return;
    setUploading(true);
    setError(null);
    try {
      setResults(await api.upload(files));
      docs.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  async function reset() {
    setUploading(true);
    try {
      await api.resetDemo();
      setSelected(null);
      setConfirmReset(false);
      docs.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Documents"
        description="Upload PDF, DOCX or TXT policies. Each file is parsed into clauses with page numbers, classified, checked for duplicates and versions, and indexed."
        actions={
          !writable ? undefined : confirmReset ? (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-ink-2">Remove all documents and reload the demo set?</span>
              <Button variant="danger" onClick={reset} loading={uploading}>Reset library</Button>
              <Button variant="ghost" onClick={() => setConfirmReset(false)}>Cancel</Button>
            </div>
          ) : (
            <Button onClick={() => setConfirmReset(true)}><RotateCcw className="size-4" /> Reset to demo set</Button>
          )
        }
      />

      {readOnly ? (
        <p className="mb-6 rounded-lg border border-rule bg-surface px-5 py-4 text-sm text-ink-2">
          This public demo is read-only, so the library stays the same for every visitor. Run RuleTrace locally to upload your own documents.
        </p>
      ) : writable && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); upload(Array.from(e.dataTransfer.files)); }}
          className={cx("mb-6 flex flex-wrap items-center gap-4 rounded-lg border border-dashed px-5 py-4", dragging ? "border-accent bg-accent-soft" : "border-rule bg-surface")}
        >
          <FileUp className="size-5 text-ink-3" aria-hidden />
          <div className="flex-1 text-sm">
            <p className="font-medium">Drop files here or choose them</p>
            <p className="text-ink-3">PDF, DOCX, TXT or MD, up to {system.data?.max_upload_mb ?? 15} MB each. {system.data?.privacy_notice}</p>
          </div>
          <input ref={input} type="file" multiple accept=".pdf,.docx,.txt,.md" className="sr-only" id="file-input" onChange={(e) => { upload(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
          <Button variant="primary" onClick={() => input.current?.click()} loading={uploading}>Choose files</Button>
        </div>
      )}

      {error && <div className="mb-4"><ErrorState message={error} /></div>}
      {results && (
        <div className="mb-6 rounded-lg border border-rule bg-surface p-4" role="status">
          <div className="mb-2 flex items-center justify-between">
            <p className="text-sm font-medium">Upload results</p>
            <button onClick={() => setResults(null)} aria-label="Dismiss upload results" className="text-ink-3"><X className="size-4" /></button>
          </div>
          <ul className="space-y-1.5 text-sm">
            {results.map((r) => (
              <li key={r.filename} className="flex flex-wrap items-start gap-2">
                <Badge tone={r.status === "ingested" ? "ok" : "contra"}>{r.status === "ingested" ? "Added" : "Rejected"}</Badge>
                <span className="font-medium">{r.filename}</span>
                <span className="text-ink-2">{r.error ?? (r.document ? `${r.document.chunk_count} clauses, classified as ${r.document.doc_type}` : "")}</span>
                {r.warnings.map((w) => <span key={w} className="w-full pl-14 text-review">{w}</span>)}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <Panel bodyClassName="p-0">
          {docs.loading && <div className="px-5"><Loading /></div>}
          {docs.error && <div className="p-5"><ErrorState message={docs.error} onRetry={docs.reload} /></div>}
          {docs.data && docs.data.length === 0 && (
            <div className="p-5"><EmptyState title="The library is empty">Upload policies above, or reset to the synthetic demo set.</EmptyState></div>
          )}
          {docs.data && docs.data.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">Documents in the library</caption>
                <thead className="border-b border-rule text-left text-ink-3">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Document</th>
                    <th className="px-3 py-2.5 font-medium">Version</th>
                    <th className="px-3 py-2.5 font-medium">Type</th>
                    <th className="px-3 py-2.5 font-medium">Effective</th>
                    <th className="px-3 py-2.5 text-right font-medium">Clauses</th>
                  </tr>
                </thead>
                <tbody>
                  {docs.data.map((d) => (
                    <tr
                      key={d.id}
                      onClick={() => setSelected(d)}
                      className={cx("cursor-pointer border-b border-rule/70 last:border-0 hover:bg-surface-2/60", selected?.id === d.id && "bg-surface-2")}
                    >
                      <td className="px-5 py-2.5">
                        <button className="text-left" onClick={() => setSelected(d)}>
                          <span className="block font-medium text-ink">{d.title}</span>
                          <span className="text-xs text-ink-3">{d.doc_code ?? "No document ID"} / {d.file_format.toUpperCase()}</span>
                        </button>
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="tabular-nums">{d.version ?? "?"}</span>{" "}
                        {!d.is_latest && <Badge tone="review">Superseded</Badge>}
                      </td>
                      <td className="px-3 py-2.5 text-ink-2">{humanize(d.doc_type)}</td>
                      <td className="px-3 py-2.5 text-ink-2 tabular-nums">{date(d.effective_date)}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{d.chunk_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <aside aria-label="Document details">
          {selected ? (
            <DocumentPanel doc={selected} writable={writable} onDeleted={() => { setSelected(null); docs.reload(); }} />
          ) : (
            <EmptyState title="Select a document">Its metadata, extracted rules and links to the original file appear here.</EmptyState>
          )}
        </aside>
      </div>
    </>
  );
}

function DocumentPanel({ doc, writable, onDeleted }: { doc: Doc; writable: boolean; onDeleted: () => void }) {
  const rules = useApi(() => api.documentRules(doc.id), [doc.id]);
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const firstChunk = useApi(() => api.document(doc.id).then((d) => d.chunks[0]?.id), [doc.id]);

  return (
    <Panel title={doc.title} description={`${doc.doc_code ?? "No ID"}, version ${doc.version ?? "unknown"}`} className="sticky top-16">
      {doc.synthetic_notice && <p className="mb-3 rounded-md bg-info-soft px-3 py-2 text-xs text-info">Synthetic demo document about a fictional company.</p>}
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="text-ink-3">Status</dt><dd>{doc.status ?? "Unknown"}{doc.is_latest ? ", current version" : ", superseded"}</dd>
        <dt className="text-ink-3">Owner</dt><dd>{doc.owner ?? "Not stated"}</dd>
        <dt className="text-ink-3">Type</dt><dd>{humanize(doc.doc_type)} <span className="text-ink-3">(by {doc.doc_type_reason})</span></dd>
        <dt className="text-ink-3">Effective</dt><dd>{date(doc.effective_date)}</dd>
        <dt className="text-ink-3">File</dt><dd className="break-all">{doc.filename}, {bytes(doc.size_bytes)}, {doc.page_count} page{doc.page_count > 1 ? "s" : ""}</dd>
        <dt className="text-ink-3">Topics</dt><dd className="flex flex-wrap gap-1">{doc.topics.map((t) => <Badge key={t}>{humanize(t)}</Badge>)}</dd>
        {doc.related_codes.length > 0 && (<><dt className="text-ink-3">References</dt><dd>{doc.related_codes.join(", ")}</dd></>)}
        {doc.near_duplicate_of && (<><dt className="text-ink-3">Duplicate?</dt><dd className="text-review">{Math.round((doc.near_duplicate_score ?? 0) * 100)}% text overlap with another document</dd></>)}
      </dl>
      <div className="mt-4 flex flex-wrap gap-2">
        {firstChunk.data && <Link href={`/evidence?chunk=${firstChunk.data}`} className="inline-flex items-center gap-1.5 rounded-md border border-rule px-3 py-1.5 text-sm hover:bg-surface-2">Read clauses</Link>}
        <a href={api.fileUrl(doc.id)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-md border border-rule px-3 py-1.5 text-sm hover:bg-surface-2">
          Open original <ExternalLink className="size-3.5" />
        </a>
      </div>

      <h3 className="mb-2 mt-5 text-sm font-semibold">Extracted rules</h3>
      {rules.loading && <Loading />}
      {rules.data && (
        <ul className="max-h-72 space-y-2 overflow-y-auto pr-1 text-sm">
          {rules.data.map((r) => (
            <li key={r.rule_id} className="border-l-2 border-rule pl-2.5">
              <span className="mr-1.5 text-xs font-medium text-ink-3">§{r.chunk.clause_id}</span>
              <Badge tone={r.modality === "prohibition" ? "contra" : r.modality === "permission" ? "ok" : r.modality === "exemption" ? "review" : "info"}>{r.modality}</Badge>
              <p className="mt-0.5 text-ink-2">{r.sentence}</p>
            </li>
          ))}
          {rules.data.length === 0 && <li className="text-ink-3">No normative rules found.</li>}
        </ul>
      )}

      {writable && <div className="mt-5 border-t border-rule pt-4">
        {confirm ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span>Delete this document and its file?</span>
            <Button variant="danger" loading={deleting} onClick={async () => { setDeleting(true); await api.deleteDocument(doc.id).catch(() => null); onDeleted(); }}>Delete</Button>
            <Button variant="ghost" onClick={() => setConfirm(false)}>Keep</Button>
          </div>
        ) : (
          <Button variant="danger" onClick={() => setConfirm(true)}><Trash2 className="size-4" /> Delete document</Button>
        )}
      </div>}
    </Panel>
  );
}
