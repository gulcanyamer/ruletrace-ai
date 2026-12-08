"""In-memory search index over chunks: BM25, dense vectors and hybrid fusion.

Why not FAISS/Chroma/Qdrant? With a few thousand chunks an exact numpy
matrix-vector product takes well under a millisecond and has no extra service
or approximation error. The SearchIndex interface would let an ANN index be
swapped in if the corpus grew to millions of chunks.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ruletrace.ingestion.metadata import version_key
from ruletrace.retrieval.bm25 import BM25Index
from ruletrace.retrieval.embeddings import Embedder
from ruletrace.retrieval.query import AnalyzedQuery, analyze_query
from ruletrace.retrieval.rerank import Reranker
from ruletrace.storage.models import DocumentRow
from ruletrace.text import tokenize


class RetrievalMethod(StrEnum):
    BM25 = "bm25"
    DENSE = "dense"
    HYBRID = "hybrid"


@dataclass(frozen=True, slots=True)
class ChunkRecord:
    chunk_id: str
    document_id: str
    doc_code: str | None
    doc_title: str
    doc_type: str
    version: str | None
    effective_date: date | None
    status: str | None
    is_latest: bool
    filename: str
    file_format: str
    text: str
    index_text: str
    section_number: str | None
    section_title: str | None
    clause_id: str | None
    page_start: int
    page_end: int
    injection_flags: tuple[str, ...]
    topics: tuple[str, ...]

    @property
    def citation_label(self) -> str:
        parts = [self.doc_code or self.doc_title]
        if self.version:
            parts.append(f"v{self.version}")
        if self.clause_id:
            parts.append(f"§{self.clause_id}")
        return " ".join(parts)

    @property
    def clause_key(self) -> str:
        """Stable identifier used by the evaluation set, e.g. 'POL-SEC-001@3.0#4.2'."""
        return f"{self.doc_code}@{self.version}#{self.clause_id or self.chunk_id}"


@dataclass(slots=True)
class SearchFilters:
    doc_codes: list[str] | None = None
    doc_types: list[str] | None = None
    latest_only: bool = True
    exclude_flagged: bool = False

    def allows(self, rec: ChunkRecord) -> bool:
        if self.doc_codes and rec.doc_code not in self.doc_codes:
            return False
        if self.doc_types and rec.doc_type not in self.doc_types:
            return False
        if self.latest_only and not rec.is_latest:
            return False
        return not (self.exclude_flagged and rec.injection_flags)


@dataclass(slots=True)
class SearchHit:
    record: ChunkRecord
    score: float
    rank: int
    bm25_score: float | None = None
    dense_score: float | None = None
    bm25_rank: int | None = None
    dense_rank: int | None = None
    rerank_score: float | None = None


@dataclass(slots=True)
class SearchResult:
    query: AnalyzedQuery
    method: RetrievalMethod
    hits: list[SearchHit]
    latency_ms: float
    reranked: bool = False
    timings: dict[str, float] = field(default_factory=dict)


class SearchIndex:
    def __init__(
        self,
        records: list[ChunkRecord],
        vectors: np.ndarray,
        embedder: Embedder,
        reranker: Reranker | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.records = records
        self.vectors = vectors
        self.embedder = embedder
        self.reranker = reranker
        self.rrf_k = rrf_k
        self.bm25 = BM25Index([tokenize(r.index_text) for r in records])
        self._by_chunk_id = {r.chunk_id: i for i, r in enumerate(records)}

    def __len__(self) -> int:
        return len(self.records)

    def get(self, chunk_id: str) -> ChunkRecord | None:
        i = self._by_chunk_id.get(chunk_id)
        return self.records[i] if i is not None else None

    # ------------------------------------------------------------------ search

    def _dense_text(self, aq: AnalyzedQuery) -> str:
        """An English-only embedder cannot read Turkish; give it the English expansion terms."""
        if (
            aq.language == "tr"
            and not getattr(self.embedder, "multilingual", False)
            and aq.expansions
        ):
            return " ".join(aq.expansions)
        return aq.retrieval_text

    def search(
        self,
        query: str | AnalyzedQuery,
        method: RetrievalMethod = RetrievalMethod.HYBRID,
        k: int = 8,
        filters: SearchFilters | None = None,
        rerank: bool = False,
    ) -> SearchResult:
        started = time.perf_counter()
        aq = query if isinstance(query, AnalyzedQuery) else analyze_query(query)
        filters = filters or SearchFilters()
        allowed = np.array([filters.allows(r) for r in self.records], dtype=bool)
        timings: dict[str, float] = {}

        bm25_scores = dense_scores = None
        if method in (RetrievalMethod.BM25, RetrievalMethod.HYBRID):
            t = time.perf_counter()
            bm25_scores = np.array(self.bm25.scores(tokenize(aq.retrieval_text)))
            timings["bm25_ms"] = (time.perf_counter() - t) * 1000
        if method in (RetrievalMethod.DENSE, RetrievalMethod.HYBRID):
            t = time.perf_counter()
            q_vec = self.embedder.encode([self._dense_text(aq)])[0]
            dense_scores = self.vectors @ q_vec if len(self.records) else np.zeros(0)
            timings["dense_ms"] = (time.perf_counter() - t) * 1000

        bm25_ranks = (
            _ranks(bm25_scores, allowed, require_positive=True) if bm25_scores is not None else {}
        )
        dense_ranks = _ranks(dense_scores, allowed) if dense_scores is not None else {}

        if method == RetrievalMethod.BM25:
            fused = {i: float(bm25_scores[i]) for i in bm25_ranks}
        elif method == RetrievalMethod.DENSE:
            fused = {i: float(dense_scores[i]) for i in dense_ranks}
        else:
            # Reciprocal Rank Fusion: robust to the very different score scales of BM25 and cosine.
            fused = {}
            for ranks in (bm25_ranks, dense_ranks):
                for i, r in ranks.items():
                    fused[i] = fused.get(i, 0.0) + 1.0 / (self.rrf_k + r)

        order = sorted(fused, key=lambda i: fused[i], reverse=True)
        candidate_n = max(k * 3, 20) if (rerank and self.reranker) else k
        hits = [
            SearchHit(
                record=self.records[i],
                score=fused[i],
                rank=pos + 1,
                bm25_score=float(bm25_scores[i]) if bm25_scores is not None else None,
                dense_score=float(dense_scores[i]) if dense_scores is not None else None,
                bm25_rank=bm25_ranks.get(i),
                dense_rank=dense_ranks.get(i),
            )
            for pos, i in enumerate(order[:candidate_n])
        ]
        reranked = False
        if rerank and self.reranker and hits:
            t = time.perf_counter()
            scores = self.reranker.score(aq.retrieval_text, [h.record.index_text for h in hits])
            for hit, s in zip(hits, scores, strict=True):
                hit.rerank_score = s
            hits.sort(key=lambda h: h.rerank_score or 0.0, reverse=True)
            for pos, hit in enumerate(hits, start=1):
                hit.rank = pos
            timings["rerank_ms"] = (time.perf_counter() - t) * 1000
            reranked = True
        return SearchResult(
            query=aq,
            method=method,
            hits=hits[:k],
            latency_ms=(time.perf_counter() - started) * 1000,
            reranked=reranked,
            timings=timings,
        )


def _ranks(
    scores: np.ndarray, allowed: np.ndarray, require_positive: bool = False
) -> dict[int, int]:
    idx = [i for i in np.argsort(-scores, kind="stable") if allowed[i]]
    if require_positive:
        idx = [i for i in idx if scores[i] > 0]
    return {int(i): rank for rank, i in enumerate(idx, start=1)}


# ---------------------------------------------------------------------- building


def latest_document_ids(documents: list[DocumentRow]) -> set[str]:
    """The latest version per doc_code (by effective date, then version number)."""
    latest: dict[str, DocumentRow] = {}
    for doc in documents:
        key = doc.doc_code or doc.id
        best = latest.get(key)
        if best is None or _recency(doc) > _recency(best):
            latest[key] = doc
    return {d.id for d in latest.values()}


def _recency(doc: DocumentRow) -> tuple:
    return (doc.effective_date or date.min, version_key(doc.version))


def build_index(
    session: Session, embedder: Embedder, reranker: Reranker | None = None, rrf_k: int = 60
) -> SearchIndex:
    documents = list(session.scalars(select(DocumentRow).options(selectinload(DocumentRow.chunks))))
    latest = latest_document_ids(documents)
    records: list[ChunkRecord] = []
    rows = []
    for doc in documents:
        for chunk in doc.chunks:
            rows.append(chunk)
            records.append(
                ChunkRecord(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    doc_code=doc.doc_code,
                    doc_title=doc.title,
                    doc_type=doc.doc_type,
                    version=doc.version,
                    effective_date=doc.effective_date,
                    status=doc.status,
                    is_latest=doc.id in latest,
                    filename=doc.filename,
                    file_format=doc.file_format,
                    text=chunk.text,
                    index_text=chunk.index_text,
                    section_number=chunk.section_number,
                    section_title=chunk.section_title,
                    clause_id=chunk.clause_id,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    injection_flags=tuple(chunk.injection_flags or ()),
                    topics=tuple(doc.topics or ()),
                )
            )
    # Embeddings are cached in the database per model, so restarts do not re-embed.
    missing = [
        i for i, c in enumerate(rows) if c.embedding is None or c.embedding_model != embedder.name
    ]
    if missing:
        new_vectors = embedder.encode([rows[i].index_text for i in missing])
        for i, vec in zip(missing, new_vectors, strict=True):
            rows[i].embedding = vec.astype(np.float32).tobytes()
            rows[i].embedding_model = embedder.name
        session.flush()
    if rows:
        vectors = np.vstack([np.frombuffer(c.embedding, dtype=np.float32) for c in rows])
    else:
        vectors = np.zeros((0, 1), dtype=np.float32)
    return SearchIndex(records, vectors, embedder, reranker, rrf_k)
