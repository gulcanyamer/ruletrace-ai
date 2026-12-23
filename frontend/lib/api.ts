// Typed client for the RuleTrace FastAPI backend. Types mirror backend/ruletrace/api/schemas.py.

export type Method = "bm25" | "dense" | "hybrid";

export interface Doc {
  id: string;
  doc_code: string | null;
  title: string;
  version: string | null;
  effective_date: string | null;
  status: string | null;
  owner: string | null;
  supersedes: string | null;
  doc_type: string;
  doc_type_reason: string;
  topics: string[];
  related_codes: string[];
  referenced_codes: string[];
  filename: string;
  file_format: string;
  size_bytes: number;
  page_count: number;
  word_count: number;
  chunk_count: number;
  is_latest: boolean;
  is_demo: boolean;
  synthetic_notice: boolean;
  near_duplicate_of: string | null;
  near_duplicate_score: number | null;
  uploaded_at: string;
}

export interface Chunk {
  id: string;
  document_id: string;
  doc_code: string | null;
  doc_title: string;
  doc_type: string;
  version: string | null;
  effective_date: string | null;
  status: string | null;
  is_latest: boolean;
  filename: string;
  file_format: string;
  clause_id: string | null;
  section_number: string | null;
  section_title: string | null;
  page_start: number;
  page_end: number;
  text: string;
  citation_label: string;
  injection_flags: string[];
}

export interface DocDetail extends Doc {
  chunks: Chunk[];
}

export interface Hit {
  chunk: Chunk;
  rank: number;
  score: number;
  bm25_score: number | null;
  dense_score: number | null;
  bm25_rank: number | null;
  dense_rank: number | null;
  rerank_score: number | null;
}

export interface SearchResponse {
  query: string;
  language: string;
  expansions: string[];
  method: Method;
  reranked: boolean;
  latency_ms: number;
  hits: Hit[];
}

export interface Quantity {
  value: number;
  unit: string;
  bound: string;
  text: string;
}

export interface Rule {
  rule_id: string;
  sentence: string;
  modality: string;
  quantities: Quantity[];
  conditions: string[];
  scope: string[];
  data_classes: string[];
  topics: string[];
  chunk: Chunk;
}

export interface Conflict {
  id: string;
  severity: "contradiction" | "needs_review";
  conflict_type: string;
  topic: string;
  explanation: string;
  reasons: string[];
  precedence_note: string | null;
  newer_rule_id: string | null;
  rule_a: Rule;
  rule_b: Rule;
}

export interface Answer {
  question: string;
  language: string;
  status: "answered" | "conflicting_evidence" | "insufficient_evidence";
  answer: string;
  citations: { source_id: string; quote: string; verified: boolean; chunk: Chunk }[];
  evidence: { source_id: string; role: string; hit: Hit }[];
  conflicts: Conflict[];
  warnings: string[];
  missing_information: string | null;
  mode: string;
  method: string;
  query_expansions: string[];
  abstention_signals: Record<string, number>;
  latency_ms: number;
  timings: Record<string, number>;
  disclaimer: string;
}

export interface VersionFamily {
  doc_code: string;
  title: string;
  versions: { document_id: string; version: string | null; effective_date: string | null; status: string | null; is_latest: boolean }[];
}

export interface ClauseChange {
  kind: "unchanged" | "renumbered" | "modified" | "added" | "removed";
  old: Chunk | null;
  new: Chunk | null;
  similarity: number;
  diff: { op: "equal" | "insert" | "delete"; text: string }[];
  notes: string[];
}

export interface VersionComparison {
  doc_code: string | null;
  from_document: Doc;
  to_document: Doc;
  summary: Record<string, number>;
  changes: ClauseChange[];
}

export interface ScenarioResult {
  scenario: string;
  outcome:
    | "compliant"
    | "non_compliant"
    | "conditionally_compliant"
    | "insufficient_information"
    | "conflicting_policies_human_review";
  summary: string;
  facets: Record<string, unknown>;
  assessments: { status: string; explanation: string; unknowns: string[]; rule: Rule }[];
  conflicts: Conflict[];
  missing_information: string[];
  risk_indicators: string[];
  next_steps: string[];
  disclaimer: string;
}

export interface GraphData {
  nodes: { id: string; doc_code: string | null; title: string; version: string | null; doc_type: string; status: string | null; is_latest: boolean; topics: string[]; conflict_count: number }[];
  edges: { id: string; source: string; target: string; kind: "references" | "supersedes" | "conflict" | "shared_topic"; label: string; weight: number; details: string[] }[];
}

export interface Stats {
  documents: number;
  current_documents: number;
  superseded_versions: number;
  uploaded_documents: number;
  chunks: number;
  pages: number;
  rules: number;
  rules_by_modality: Record<string, number>;
  conflicts_by_severity: Record<string, number>;
  conflicts_by_topic: Record<string, number>;
  doc_types: Record<string, number>;
  formats: Record<string, number>;
  topics: Record<string, number>;
  injection_flagged_chunks: number;
}

export interface SystemInfo {
  version: string;
  embedding_backend: string;
  embedding_model: string;
  reranker: string;
  llm_provider: string;
  llm_model: string | null;
  sends_data_externally: boolean;
  privacy_notice: string;
  read_only: boolean;
  max_upload_mb: number;
  supported_formats: string[];
}

export interface UploadResult {
  filename: string;
  status: "ingested" | "rejected";
  document: Doc | null;
  warnings: string[];
  error: string | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "The API server is not reachable. Start the backend and try again.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    throw new ApiError(res.status, body?.message ?? `Request failed with status ${res.status}.`);
  }
  return body as T;
}

const json = (data: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  system: () => request<SystemInfo>("/system"),
  stats: () => request<Stats>("/stats"),
  documents: () => request<Doc[]>("/documents"),
  document: (id: string) => request<DocDetail>(`/documents/${id}`),
  documentRules: (id: string) => request<Rule[]>(`/documents/${id}/rules`),
  upload: (files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return request<UploadResult[]>("/documents", { method: "POST", body: form });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  resetDemo: () => request<UploadResult[]>("/documents/demo/reset", { method: "POST" }),
  chunk: (id: string) => request<Chunk>(`/chunks/${id}`),
  search: (query: string, method: Method, latestOnly: boolean, k = 8) =>
    request<SearchResponse>("/search", json({ query, method, k, filters: { latest_only: latestOnly } })),
  ask: (question: string, method: Method = "hybrid", latestOnly = true) =>
    request<Answer>("/ask", json({ question, method, filters: { latest_only: latestOnly } })),
  conflicts: (includeSuperseded = false) => request<Conflict[]>(`/conflicts?include_superseded=${includeSuperseded}`),
  versions: () => request<VersionFamily[]>("/versions"),
  compare: (from: string, to: string) => request<VersionComparison>(`/versions/compare?from=${from}&to=${to}`),
  scenario: (scenario: string) => request<ScenarioResult>("/scenarios/analyze", json({ scenario })),
  graph: () => request<GraphData>("/graph"),
  evaluation: () => request<EvalReport>("/evaluation"),
  fileUrl: (docId: string, page?: number) => `/api/documents/${docId}/file${page ? `#page=${page}` : ""}`,
};

// The evaluation report is a loosely typed JSON document produced by the runner.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type EvalReport = Record<string, any>;
