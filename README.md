# RuleTrace AI

**Evidence-first document and policy analysis.** Ask questions about a set of internal policies and get answers that cite the exact clause, page, section and version, or an explicit "the documents don't say". Compare policy versions, find rules that contradict each other, and check a scenario against every applicable rule.

**[Live demo](https://ruletrace-ai.onrender.com)** (read-only, synthetic documents). It runs on a free instance that sleeps when idle, so the first load can take about a minute. Try [a question where two policies disagree](https://ruletrace-ai.onrender.com/assistant?q=How%20long%20are%20access%20logs%20retained%3F).

![RuleTrace AI demo](docs/demo.gif)

> **All documents in this repository are synthetic.** "Quillon Systems Inc." and "Brightwell Freight Ltd." are fictional companies invented for this project. No real organisation's policies, names, logos or data are used.

RuleTrace AI is a portfolio project. It is not a legal or compliance tool, and its outputs are not legal advice.

## Why

Policy questions inside a company ("Can I work from Spain for three weeks?", "How long do we keep access logs?") are rarely answered by a single document. The handbook says one thing, the security policy says another, and last year's version is still on the intranet. A chatbot that answers fluently but can't show *which clause* it relied on, or that hides a contradiction between two policies, is worse than no answer.

RuleTrace AI is built around three commitments:

1. **Every claim is traceable.** Answers quote the source verbatim with document, version, page and section. The quote is checked against the source text before it is shown.
2. **Silence is a valid answer.** If the retrieved evidence doesn't cover the question, the system abstains instead of guessing.
3. **Conflicts are surfaced, not resolved silently.** Contradictory rules are shown side by side, and anything that needs judgement is routed to a human.

## Features

| Area | What it does |
|---|---|
| **Ingestion** | PDF, DOCX and TXT upload with magic-byte validation and size limits. Header metadata (document ID, version, effective date, status, owner, supersedes), clause-level chunking with page and section tracking, document-type classification, exact and near-duplicate detection, version families. |
| **Retrieval** | BM25 (own implementation), dense embeddings (WordLlama offline by default; sentence-transformers optional), hybrid search with Reciprocal Rank Fusion, optional cross-encoder reranking, metadata filters (type, topic, document, current versions only). Turkish questions are supported through a domain glossary in offline mode. |
| **Evidence-based answers** | Extractive answers by default (no LLM). Optional local LLM through Ollama or an OpenAI-compatible endpoint; every quote the model produces is verified against the source, and unverifiable answers fall back to extractive mode. Abstention when evidence is insufficient. Supporting and conflicting evidence are listed separately. |
| **Policy conflict detection** | Rule extraction (obligation / prohibition / permission / exemption, quantities with bounds, conditions, scope, data classes). Detects numeric mismatches and opposite modalities across documents, separates *contradictions* from cases that *need review* (conditional permissions, narrower scope), and notes which document probably takes precedence. |
| **Version comparison** | Aligns clauses across versions and shows added, removed and changed rules with word-level diffs and notes on what changed in the rule (e.g. a stricter number). |
| **Scenario simulator** | Describe a situation in English or Turkish. Facets (device, location, data class, duration, approvals…) are extracted and every applicable rule is assessed. Outcome: *Compliant*, *Non-compliant*, *Conditionally compliant*, *Insufficient information* or *Conflicting policies – human review*. |
| **Relationship graph** | Documents connected by references, supersedes, conflicts and shared topics. |
| **Evaluation dashboard** | Recall@K, Precision@K, MRR, citation precision and recall, quote verification, abstention accuracy, conflict precision and recall, scenario accuracy and latency, comparing BM25, dense and hybrid retrieval. All numbers come from the benchmark script in this repository. |
| **Prompt-injection handling** | Document text is treated as untrusted data. Suspicious passages are flagged at ingestion and excluded from answers and rule extraction; instructions embedded in questions are stripped before retrieval. See [limitations](docs/limitations.md) for what this does *not* guarantee. |

## Screenshots

| | |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Assistant](docs/screenshots/assistant.png) |
| **Overview**: corpus status and open conflicts | **Assistant**: answer with verified citations and a flagged conflict |
| ![Conflicts](docs/screenshots/conflicts.png) | ![Versions](docs/screenshots/versions.png) |
| **Conflicts**: contradictions vs. needs review | **Versions**: clause-level diff between v2.0 and v3.0 |
| ![Scenario](docs/screenshots/scenario.png) | ![Evaluation](docs/screenshots/evaluation.png) |
| **Scenario simulator** | **Evaluation dashboard** |
| ![Evidence](docs/screenshots/evidence.png) | ![Dark mode](docs/screenshots/dark-assistant.png) |
| **Evidence viewer** | **Dark mode** |

More: [documents](docs/screenshots/documents.png), [relationship graph](docs/screenshots/relationships.png), [dark overview](docs/screenshots/dark-overview.png).

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        U[Upload PDF / DOCX / TXT] --> V[Validate type and size]
        V --> P[Parse pages and sections]
        P --> M[Metadata and classification]
        M --> D[Duplicate and version check]
        D --> I[Injection scan]
        I --> C[Clause-level chunks]
    end

    C --> DB[(SQLite: documents, chunks, embeddings)]
    DB --> IDX[Search index: BM25 + dense vectors]
    DB --> RX[Rule extraction]

    subgraph Analysis
        Q[Question EN / TR] --> QA[Query analysis and TR→EN expansion]
        QA --> H[Hybrid retrieval with RRF]
        IDX --> H
        H --> AB{Enough evidence?}
        AB -- no --> ABS[Abstain]
        AB -- yes --> G[Extractive answer or optional LLM]
        G --> QV[Quote verification]
        RX --> CF[Conflict detection]
        RX --> VC[Version comparison]
        RX --> SC[Scenario simulator]
        CF --> QV
    end

    QV --> API[FastAPI REST API]
    CF --> API
    VC --> API
    SC --> API
    DB --> GR[Relationship graph] --> API
    API --> UI[Next.js interface]
```

More detail in [docs/architecture.md](docs/architecture.md); the reasons behind the main choices are in [docs/decisions.md](docs/decisions.md).

**Stack:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 with SQLite, NumPy, pypdf, python-docx, WordLlama · Next.js 16, React 19, TypeScript, Tailwind CSS 4, Recharts, React Flow · Docker Compose, GitHub Actions.

## Quick start

### Docker

```bash
cp .env.example .env          # optional; the defaults work offline
docker compose up --build
```

Open http://localhost:3000. The API is on http://localhost:8000 (interactive docs at `/docs`). The demo corpus is loaded on first start.

### Public read-only demo

`deploy/Dockerfile` builds one image in which FastAPI also serves the exported frontend, so it needs a single port and fits in 512 MB of memory. Uploads, deletes and resets are disabled (`RULETRACE_READ_ONLY=true`). [`render.yaml`](render.yaml) deploys it on Render's free plan.

```bash
docker build -f deploy/Dockerfile -t ruletrace-demo .
docker run --rm -p 7860:7860 ruletrace-demo     # http://localhost:7860
```

### Local development

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22.

```bash
# backend
cd backend
uv sync
uv run uvicorn ruletrace.api.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm ci
npm run dev
```

### Tests and benchmark

```bash
cd backend
uv run pytest -q                                  # unit and API tests
uv run ruff check . && uv run ruff format --check .
uv run python ../scripts/run_evaluation.py        # writes eval/results/latest.{json,md}
```

The benchmark runs offline in a few seconds and needs no API key.

## Models and data privacy

| Setting | What runs | Does document text leave your machine? |
|---|---|---|
| `RULETRACE_LLM_PROVIDER=extractive` (default) | No LLM; answers are verbatim quotations | **No** |
| `RULETRACE_LLM_PROVIDER=ollama` | Local LLM through Ollama (`docker compose --profile llm up`) | **No** |
| `RULETRACE_LLM_PROVIDER=openai_compatible` | Any OpenAI-compatible API | **Yes.** Retrieved passages and the question are sent to that provider, which may charge for usage. The UI and `/api/system` show a warning when this is active. |
| `RULETRACE_EMBEDDING_BACKEND=wordllama` (default) | Static embeddings bundled in the pip package | No; no download needed |
| `RULETRACE_EMBEDDING_BACKEND=sentence-transformers` | Multilingual transformer (`uv sync --extra neural`) | No, but the model is downloaded from Hugging Face once |

Uploaded files and the database live in `var/` (or the `ruletrace-data` Docker volume) and are git-ignored. Only the synthetic demo documents are in the repository.

## Example questions

Try these in the Assistant (checked against the running demo):

- *How many characters must a password have?* → quotes POL-SEC-001 v3.0 (14 characters) and POL-IAM-002 v1.2 (12 characters) and flags the contradiction.
- *How long are access logs retained?* → 12 months in the retention schedule vs. 18 months in the security policy.
- *Şifremi ne sıklıkla değiştirmem gerekiyor?* → Turkish question, English sources: 90-day rotation vs. "rotation not required".
- *What is the company's policy on bringing pets to the office?* → abstains.
- Versions page: POL-SEC-001 v2.0 → v3.0 shows, clause by clause, that the minimum password length went from 12 to 14 characters, password rotation became an exemption, screen lock dropped from 10 to 5 minutes and incident reporting from 24 to 4 hours.
- Scenario: *An employee wants to access confidential company files from a personal laptop while working abroad.* → conflicting policies, human review.

A known failure: *What is the minimum password length?* abstains, because the abstention gate counts query terms and the source says "at least 14 characters long" rather than "minimum length". It is one of the test-split errors in the results below and was left unfixed so the test split stays untuned.

## Evaluation results

Measured with `scripts/run_evaluation.py` on the configuration shipped here (WordLlama embeddings, extractive answers, no reranker). Full report: [eval/results/latest.md](eval/results/latest.md). Method and caveats: [docs/evaluation.md](docs/evaluation.md).

**Retrieval** (51 answerable questions)

| Method | Recall@1 | Recall@3 | Recall@5 | Precision@3 | MRR |
|---|---|---|---|---|---|
| BM25 | 0.711 | 0.900 | 0.944 | 0.412 | 0.903 |
| Dense | 0.753 | 0.904 | 0.954 | 0.412 | 0.935 |
| Hybrid (RRF) | 0.750 | 0.930 | 0.967 | 0.425 | 0.940 |

**Answers** (abstention thresholds tuned on the dev split only)

| Split | n | Abstention accuracy | Citation precision | Citation recall |
|---|---|---|---|---|
| dev | 32 | 100.0% | 90.4% | 92.6% |
| test | 31 | 90.3% | 89.6% | 93.1% |

**Conflict detection**

| Corpus | Gold pairs | Precision | Recall |
|---|---|---|---|
| Demo (detector developed here) | 12 | 0.92 | 0.92 |
| Brightwell (former held-out, now used for development) | 6 | 0.75 | 0.50 |
| Blind test (written before the latest changes were run on it) | 8 | – (no predictions) | 0.00 |

**Scenario simulator:** 7 of 10 scenarios correct (70%).

How to read these numbers:

- The datasets are small and synthetic; one question moves a rate by 2–5 points.
- The same person wrote the corpus, the labels and the system, so in-corpus numbers overstate real-world quality.
- The blind conflict result is the honest one. Subject matching, embedding similarity and bound-aware number checks raised recall on the former held-out set from 0.17 to 0.50, but those gains did not carry over to new wording: on the blind set the detector finds none of the 8 conflicts (it did not find any before the change either). Most blind rules are phrased without a modal verb ("are kept for 12 months", "are performed weekly") or with very different words on each side. See [docs/evaluation.md](docs/evaluation.md#conflict-detection-round-2).
- Quote verification is 100% by construction in extractive mode. It only becomes a real measurement with an LLM, which has not been benchmarked here because no LLM was available in the build environment.
- Similarity and fusion scores are ranking signals, never probabilities that an answer is correct, and the UI does not present them as such.

## Project structure

```
backend/ruletrace/
  ingestion/     parsers, metadata, classification, chunking, pipeline
  retrieval/     BM25, embeddings, reranker, query analysis, hybrid index
  rules/         rule extraction, conflicts, version comparison, scenarios
  generation/    answer service, abstention, LLM clients, prompts
  graph/         document relationship graph
  evaluation/    metrics, benchmark runner, report
  api/           FastAPI app and routers
backend/tests/   unit and API tests
frontend/        Next.js interface
data/demo/       12 synthetic Quillon Systems documents (source + rendered)
data/heldout/    4 synthetic Brightwell Freight documents (former held-out, now development)
data/blind/      4 synthetic Corvane Instruments documents for blind conflict testing
eval/            QA set, conflict gold labels, scenarios, results
deploy/          single-container demo image
scripts/         document generator, benchmark CLI
docs/            architecture, decisions, API, evaluation, limitations, screenshots
```

## Documentation

- [Architecture](docs/architecture.md)
- [Technical decisions](docs/decisions.md)
- [API reference](docs/api.md)
- [Evaluation method](docs/evaluation.md)
- [Limitations and security notes](docs/limitations.md)

## Known limitations

The short version (details in [docs/limitations.md](docs/limitations.md)):

- Rule extraction and conflict detection are pattern-based and developed on the demo and Brightwell corpora. Recall on the blind test corpus is 0.00 (0 of 8).
- Offline Turkish support relies on a glossary; Turkish questions outside it retrieve poorly unless the multilingual embedding backend is enabled.
- Extractive answers quote English sources even for Turkish questions.
- Prompt-injection detection is heuristic. It reduces risk but cannot guarantee that every injection is caught.
- No authentication, multi-tenancy or OCR for scanned PDFs.
- Brute-force vector search in memory is fine for hundreds of documents, not for millions.

## Future work

- Learned rule extraction (a small fine-tuned model or LLM-assisted extraction with verification) to lift blind-test conflict recall, starting with rules stated as plain facts ("are kept for 12 months").
- Benchmark LLM mode (faithfulness, quote verification) with a local model on a larger, independently labelled dataset.
- Multilingual embeddings by default once model download is acceptable; Turkish answer generation.
- Authentication, per-user workspaces and audit logs.
- OCR for scanned documents, table extraction.
- A vector database (pgvector or similar) for larger corpora.

## License

[MIT](LICENSE). The synthetic documents in `data/` are part of this project and covered by the same license.
