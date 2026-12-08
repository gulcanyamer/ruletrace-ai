# Architecture

RuleTrace AI is a FastAPI backend (`backend/ruletrace`) and a Next.js frontend (`frontend/`). The frontend talks to the backend only through the REST API; in Docker the Next.js server proxies `/api/*` to the backend container.

## Data flow

```mermaid
flowchart TB
    subgraph ingest["Ingestion (ruletrace/ingestion)"]
        A[bytes + filename] --> B["parsers.py<br/>magic-byte check, PDF/DOCX/TXT text per page,<br/>boilerplate removal, cross-page line joining"]
        B --> C["metadata.py<br/>Document ID, version, effective date,<br/>status, owner, supersedes, references"]
        C --> D["classify.py<br/>doc type + topics"]
        D --> E["pipeline.py<br/>duplicate checks (hash, text, code+version,<br/>near-duplicate Jaccard ≥ 0.85), injection scan"]
        E --> F["chunking.py<br/>clause-level chunks with section titles,<br/>page numbers, word-window fallback"]
    end
    F --> G[("SQLite<br/>documents, chunks,<br/>embeddings per model")]
    G --> H["retrieval/index.py<br/>BM25 + dense matrix in memory"]
    G --> R["rules/extraction.py<br/>modality, quantities, conditions,<br/>scope, data classes, topics"]
    H --> S["generation/answerer.py"]
    R --> K["rules/conflicts.py"]
    R --> V["rules/versions.py"]
    R --> X["rules/scenario.py"]
    K --> S
    G --> Y["graph/relationships.py"]
```

`services.py` (`RuleTraceService`) owns the database session, the search index and the derived rule/conflict caches. It rebuilds the index and caches whenever a document is uploaded or deleted. The API routers are thin wrappers around it.

## Ingestion

- **Validation.** The declared extension must match the file's magic bytes (`%PDF`, ZIP for DOCX, valid UTF-8 for TXT). Files over `RULETRACE_MAX_UPLOAD_MB` are rejected before parsing.
- **Parsing.** PDF text comes from pypdf page by page. Repeated headers/footers are removed, and a line that continues on the next page is joined back so that a clause split by a page break stays one clause. DOCX paragraphs and TXT lines are treated as one logical page.
- **Metadata.** The header block (`Document ID:`, `Version:`, `Effective Date:`…) is parsed with regular expressions. Missing fields stay empty rather than being guessed.
- **Duplicates and versions.** An exact byte hash, an identical normalised text, or an existing document with the same code and version is rejected. A Jaccard similarity of 0.85 or more over word shingles is reported as a near-duplicate warning. Documents with the same code form a version family; the one with the latest effective date (then the highest version number) is "current".
- **Chunking.** Numbered clauses (`4.1 …`) become chunks, carrying their section number, section title and page. Text without clause numbering falls back to overlapping word windows. Each chunk also has a "contextual text" (document title + section title + clause) used for embedding.
- **Injection scan.** Each chunk is checked against heuristic patterns (`security.py`). Flagged chunks are stored and shown in the UI with a warning but are never used as evidence or as a source of rules.

## Retrieval

- **BM25** over a tokenizer with a small English stemmer and Turkish-aware lowercasing.
- **Dense** search: cosine similarity over a NumPy matrix. The default embedder is WordLlama (static token embeddings, CPU-only, bundled weights). `sentence-transformers` is an optional extra; a hashing embedder is used in tests.
- **Hybrid**: Reciprocal Rank Fusion (`k = 60`) of the BM25 and dense rankings. RRF uses ranks only, so the two incompatible score scales never need calibrating.
- **Filters**: document code, document type and `latest_only` (default: superseded versions are excluded unless the question mentions versions).
- **Reranking** (optional): a cross-encoder rescores the fused top candidates.
- **Turkish questions**: `query.py` detects Turkish and appends English terms from a domain glossary, plus acronyms and document codes. When the embedder is not multilingual, the dense query uses only the English expansion.

## Answering

`AnswerService.answer()`:

1. Sanitises the question: injected instructions ("ignore previous instructions…") are removed before retrieval and reported as a warning.
2. Retrieves the top `k` chunks with the chosen method.
3. **Abstention gate.** Computes the share of content query terms (synonym-aware, version words removed) that appear in the best evidence, and the best dense similarity. Below `min_query_term_coverage` (0.5) or `min_dense_similarity` (0.35) the service answers "insufficient evidence" and lists what it searched for. Thresholds were chosen on the dev split.
4. **Evidence selection.** Keeps chunks that cover the query terms well enough, then checks the extracted rules of those chunks against the conflict list. Conflicting pairs are returned separately as conflicting evidence.
5. **Generation.**
   - *Extractive* (default): the answer is a list of verbatim sentences from the evidence with `[S1: CODE vX §clause]` citations.
   - *LLM*: the prompt contains the evidence as clearly delimited, untrusted data and asks for JSON with quoted spans. Every quote is checked with `quote_in_text` against its cited chunk. Unverifiable quotes are dropped; if none remain, the service falls back to the extractive answer and says so.
6. Returns status (`answered`, `conflicting_evidence`, `insufficient_evidence`), citations, evidence with scores labelled as ranking signals, conflicts, warnings and timings.

## Rules, conflicts, versions, scenarios

- **Extraction** (`rules/extraction.py`) turns each normative clause into a `Rule`: modality (obligation, prohibition, permission, exemption), quantities with bounds (`at least 14 characters` → `≥ 14 characters`), conditions (`only if`, `with written approval`), scope (who), data classes (Confidential, Restricted…) and topics from a fixed taxonomy (`RULE_TOPICS`). Sections such as Purpose or Definitions are skipped.
- **Conflicts** (`rules/conflicts.py`) compare rules from *different current documents* that share a topic:
  - numeric mismatch on the same unit and topic → contradiction;
  - opposite modality (obligation vs prohibition, permission vs prohibition) with enough word overlap → contradiction;
  - a permission that depends on a condition, or rules with a narrower scope → needs review;
  - disjoint data classes → no conflict.
  Each conflict carries the reasons, the newer rule and a precedence note (newer effective date, or an explicit "this policy prevails" clause).
- **Versions** (`rules/versions.py`) align clauses between two versions by text similarity, with a second pass for rewritten clauses, then classify each pair as unchanged, renumbered, modified, added or removed, with word diffs and notes such as "Value changed: 12 characters -> 14 characters".
- **Scenarios** (`rules/scenario.py`) extract facets from the description (device ownership, location and country, data class, duration, approvals, VPN, external AI tools…), decide which rules apply, assess each one as satisfied / violated / conditional / unknown, and combine them into one of five outcomes. Conflicting applicable rules always lead to "Conflicting policies – human review".

## Graph

`graph/relationships.py` builds nodes for documents and edges for explicit references (`Related Documents`, codes mentioned in the text), `supersedes`, detected conflicts and shared topics.

## API and frontend

The API is documented in [api.md](api.md) and live at `/docs` (OpenAPI). The frontend is a Next.js App Router application with one page per section: Overview, Assistant, Documents, Evidence, Conflicts (and version comparison), Scenarios, Relationships, Evaluation and Settings. It uses Recharts for evaluation charts and React Flow for the graph. Fonts are bundled through Fontsource so the UI works offline.

## Observability

Every request is logged with method, path, status and duration (`logging_config.py`), as key=value text or JSON (`RULETRACE_LOG_JSON=true`, the default in Docker). Answers include per-stage timings.
