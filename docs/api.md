# API reference

Base URL: `http://localhost:8000`. Interactive OpenAPI docs: `/docs`. All bodies are JSON unless noted. Errors return `{"detail": "..."}` with a 4xx/5xx status.

Scores returned by search and ask endpoints are **ranking signals** (BM25, cosine similarity or RRF fusion scores). They are not probabilities that an answer is correct.

## System

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | `{"status": "ok", "chunks_indexed": 149}` |
| GET | `/api/system` | Active embedding model, LLM provider, reranker, thresholds and a privacy notice. `sends_data_externally` is `true` when an external LLM API is configured; `read_only` is `true` when the library cannot be changed. |
| GET | `/api/stats` | Corpus counts: documents, current versions, chunks, rules by modality, conflicts by severity and topic. |
| GET | `/api/evaluation` | The latest benchmark report (`eval/results/latest.json`). |

## Documents

| Method | Path | Description |
|---|---|---|
| GET | `/api/documents` | List documents with metadata, version status and flags. |
| POST | `/api/documents` | Upload one or more files (`multipart/form-data`, field `files`). Returns one result per file with status `ingested` or `rejected` (invalid type, too large, duplicate) and warnings such as near-duplicate or suspicious content. |
| POST | `/api/documents/demo/reset` | Delete everything and reload the synthetic demo corpus. |
| GET | `/api/documents/{id}` | Metadata, chunks and flags for one document. |
| GET | `/api/documents/{id}/file` | The original file. |
| GET | `/api/documents/{id}/rules` | Rules extracted from the document. |
| DELETE | `/api/documents/{id}` | Delete a document and rebuild the index. |

```bash
curl -F "files=@my-policy.pdf" http://localhost:8000/api/documents
```

## Search and answers

### `POST /api/search`

```json
{
  "query": "screen lock timeout",
  "method": "hybrid",          // "bm25" | "dense" | "hybrid"
  "k": 8,
  "filters": {"doc_codes": ["POL-SEC-001"], "doc_types": ["policy"], "latest_only": true},
  "rerank": false
}
```

Returns ranked chunks with citation labels, page, section and the method's score.

### `POST /api/ask`

```json
{"question": "How long are access logs retained?", "method": "hybrid", "use_llm": true}
```

Response (abridged):

```json
{
  "status": "conflicting_evidence",       // "answered" | "conflicting_evidence" | "insufficient_evidence"
  "language": "en",
  "answer": "According to the retrieved policy text: ...",
  "citations": [{"source_id": "S1", "quote": "Security logs must be retained for 12 months.", "verified": true,
                 "chunk": {"doc_code": "POL-RET-010", "version": "1.0", "clause_id": "2.1", "page": 1, "...": "..."}}],
  "evidence": [...],
  "conflicts": [{"severity": "contradiction", "conflict_type": "numeric_mismatch", "topic": "log_retention",
                 "reasons": ["Different values for the same requirement: ..."], "precedence_note": "..."}],
  "warnings": [],
  "missing_information": null,
  "mode": "extractive",
  "abstention_signals": {"query_term_coverage": 1.0, "max_dense_similarity": 0.71},
  "timings": {...},
  "disclaimer": "..."
}
```

`use_llm` only has an effect when an LLM provider is configured.

### `GET /api/chunks/{chunk_id}`

One chunk with its document metadata, used by the evidence viewer.

## Policy analysis

| Method | Path | Description |
|---|---|---|
| GET | `/api/rules` | All extracted rules of current documents. |
| GET | `/api/conflicts` | Detected conflicts with severity (`contradiction` / `needs_review`), type, topic, reasons and precedence note. |
| GET | `/api/versions` | Version families (documents with more than one version). |
| GET | `/api/versions/compare?from={id}&to={id}` | Clause-level comparison: summary counts and changes (`added`, `removed`, `modified`, `renumbered`, `unchanged`) with word diffs and notes. |
| POST | `/api/scenarios/analyze` | `{"scenario": "..."}` → extracted facets, assessment per applicable rule, outcome and explanation. |
| GET | `/api/graph` | Nodes (documents) and edges (`references`, `supersedes`, `conflict`, `shared_topic`). |

Scenario outcomes: `compliant`, `non_compliant`, `conditionally_compliant`, `insufficient_information`, `conflicting_policies_human_review`. The response includes a disclaimer that this is decision support, not a legal ruling.
