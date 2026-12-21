"""Application service: owns the database, the search index and derived analyses.

The API layer calls this class; it holds no HTTP concerns, which keeps it easy
to test and to reuse from the evaluation runner and CLI scripts.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ruletrace.config import Settings
from ruletrace.errors import NotFoundError, RuleTraceError, ValidationFailed
from ruletrace.generation.answerer import AbstentionPolicy, Answer, AnswerService
from ruletrace.generation.llm import create_llm_client
from ruletrace.graph.relationships import DocumentGraph, build_graph
from ruletrace.ingestion.metadata import version_key
from ruletrace.ingestion.pipeline import ingest_bytes
from ruletrace.retrieval.embeddings import Embedder, create_embedder
from ruletrace.retrieval.index import (
    ChunkRecord,
    RetrievalMethod,
    SearchFilters,
    SearchIndex,
    SearchResult,
    build_index,
    latest_document_ids,
)
from ruletrace.retrieval.rerank import create_reranker
from ruletrace.rules.conflicts import ConflictFinding, detect_conflicts
from ruletrace.rules.extraction import Rule, extract_rules
from ruletrace.rules.scenario import ScenarioResult, simulate
from ruletrace.rules.versions import ClauseChange, compare_versions
from ruletrace.storage.db import Database
from ruletrace.storage.models import ChunkRow, DocumentRow

logger = logging.getLogger(__name__)


@dataclass
class UploadOutcome:
    filename: str
    document: DocumentRow | None
    warnings: list[str]
    error: str | None = None


class RuleTraceService:
    def __init__(self, settings: Settings, embedder: Embedder | None = None) -> None:
        self.settings = settings
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(settings.database_url)
        self.embedder = embedder or create_embedder(settings)
        self.reranker = create_reranker(settings)
        self.llm = create_llm_client(settings)
        self._lock = threading.RLock()
        self.index: SearchIndex | None = None
        self.conflicts: list[ConflictFinding] = []
        self.answers: AnswerService | None = None

    # ------------------------------------------------------------------ lifecycle

    def startup(self) -> None:
        self.db.create_all()
        with self.db.session() as s:
            empty = s.scalar(select(func.count(DocumentRow.id))) == 0
        if empty and self.settings.load_demo_on_startup:
            self.load_demo_documents()
        else:
            self.rebuild()

    def rebuild(self) -> None:
        with self._lock, self.db.session() as s:
            self.index = build_index(s, self.embedder, self.reranker, self.settings.rrf_k)
            self.conflicts = detect_conflicts(self.index.records, embedder=self.embedder)
            self.answers = AnswerService(
                self.index,
                self.conflicts,
                self.llm,
                AbstentionPolicy(
                    self.settings.min_query_term_coverage, self.settings.min_dense_similarity
                ),
                top_k=self.settings.retrieval_top_k,
            )
        logger.info(
            "index rebuilt: %d chunks, %d conflict findings", len(self.index), len(self.conflicts)
        )

    def load_demo_documents(self, reset: bool = False) -> list[UploadOutcome]:
        with self._lock:
            if reset:
                self.db.drop_all()
                self.db.create_all()
            files = sorted(p for p in self.settings.demo_documents_dir.glob("*") if p.is_file())
            outcomes = self._ingest_files([(p.name, p.read_bytes()) for p in files], is_demo=True)
            self.rebuild()
            return outcomes

    # ------------------------------------------------------------------ documents

    def upload(self, files: list[tuple[str, bytes]]) -> list[UploadOutcome]:
        if not files:
            raise ValidationFailed("No files were uploaded.")
        if len(files) > 20:
            raise ValidationFailed("Upload at most 20 files at a time.")
        with self._lock:
            outcomes = self._ingest_files(files, is_demo=False)
            if any(o.document for o in outcomes):
                self.rebuild()
            return outcomes

    def _ingest_files(self, files: list[tuple[str, bytes]], is_demo: bool) -> list[UploadOutcome]:
        outcomes = []
        for name, data in files:
            try:
                with self.db.session() as s:
                    result = ingest_bytes(
                        s,
                        name,
                        data,
                        self.settings.uploads_dir,
                        max_bytes=self.settings.max_upload_mb * 1024 * 1024,
                        is_demo=is_demo,
                    )
                outcomes.append(UploadOutcome(name, result.document, result.warnings))
            except RuleTraceError as exc:
                outcomes.append(UploadOutcome(Path(name).name, None, [], exc.message))
        return outcomes

    def list_documents(self) -> tuple[list[DocumentRow], set[str]]:
        with self.db.session() as s:
            docs = list(
                s.scalars(
                    select(DocumentRow)
                    .options(selectinload(DocumentRow.chunks))
                    .order_by(DocumentRow.doc_code, DocumentRow.version)
                )
            )
        return docs, latest_document_ids(docs)

    def get_document(self, doc_id: str) -> DocumentRow:
        with self.db.session() as s:
            doc = s.scalar(
                select(DocumentRow)
                .options(selectinload(DocumentRow.chunks))
                .where(DocumentRow.id == doc_id)
            )
        if doc is None:
            raise NotFoundError(f"Document '{doc_id}' was not found.")
        return doc

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            with self.db.session() as s:
                doc = s.get(DocumentRow, doc_id)
                if doc is None:
                    raise NotFoundError(f"Document '{doc_id}' was not found.")
                path = Path(doc.stored_path)
                s.delete(doc)
            path.unlink(missing_ok=True)
            self.rebuild()

    def document_file(self, doc_id: str) -> tuple[Path, DocumentRow]:
        doc = self.get_document(doc_id)
        path = Path(doc.stored_path).resolve()
        if not path.is_relative_to(self.settings.uploads_dir.resolve()) or not path.exists():
            raise NotFoundError("The original file is not available.")
        return path, doc

    def get_chunk(self, chunk_id: str) -> ChunkRecord:
        rec = self._index().get(chunk_id)
        if rec is None:
            raise NotFoundError(f"Chunk '{chunk_id}' was not found.")
        return rec

    def document_records(self, doc_id: str) -> list[ChunkRecord]:
        return [r for r in self._index().records if r.document_id == doc_id]

    # ------------------------------------------------------------------ analysis

    def _index(self) -> SearchIndex:
        if self.index is None:
            self.rebuild()
        assert self.index is not None
        return self.index

    def search(
        self, query: str, method: RetrievalMethod, k: int, filters: SearchFilters, rerank: bool
    ) -> SearchResult:
        if rerank and self.reranker is None:
            raise ValidationFailed(
                "Reranking is disabled. Set RULETRACE_RERANKER=cross-encoder to enable it."
            )
        return self._index().search(query, method, k, filters, rerank)

    def ask(
        self, question: str, method: RetrievalMethod, filters: SearchFilters, use_llm: bool
    ) -> Answer:
        self._index()
        assert self.answers is not None
        return self.answers.answer(question, method, filters, use_llm)

    def rules(self, latest_only: bool = True) -> list[Rule]:
        return [
            r
            for rec in self._index().records
            if rec.is_latest or not latest_only
            for r in extract_rules(rec)
        ]

    def conflict_findings(self, include_superseded: bool = False) -> list[ConflictFinding]:
        if include_superseded:
            return detect_conflicts(
                self._index().records, latest_only=False, embedder=self.embedder
            )
        return self.conflicts

    def version_families(self) -> list[dict]:
        docs, latest = self.list_documents()
        families: dict[str, list[DocumentRow]] = {}
        for d in docs:
            families.setdefault(d.doc_code or d.id, []).append(d)
        out = []
        for code, items in sorted(families.items()):
            items.sort(key=lambda d: version_key(d.version))
            out.append(
                {"doc_code": code, "title": items[-1].title, "documents": items, "latest": latest}
            )
        return out

    def compare(
        self, from_doc_id: str, to_doc_id: str
    ) -> tuple[DocumentRow, DocumentRow, list[ClauseChange]]:
        old, new = self.get_document(from_doc_id), self.get_document(to_doc_id)
        if old.doc_code != new.doc_code:
            raise ValidationFailed(
                "Only versions of the same document (same document ID) can be compared."
            )
        return (
            old,
            new,
            compare_versions(self.document_records(old.id), self.document_records(new.id)),
        )

    def simulate(self, scenario: str) -> ScenarioResult:
        return simulate(scenario, self._index().records, self.conflicts)

    def graph(self) -> DocumentGraph:
        docs, latest = self.list_documents()
        return build_graph(docs, latest, self.conflicts, self._index().records)

    def stats(self) -> dict:
        docs, latest = self.list_documents()
        records = self._index().records
        rules = self.rules()
        with self.db.session() as s:
            flagged = sum(1 for c in s.scalars(select(ChunkRow)) if c.injection_flags)
        return {
            "documents": len(docs),
            "current_documents": len(latest),
            "superseded_versions": len(docs) - len(latest),
            "uploaded_documents": sum(1 for d in docs if not d.is_demo),
            "chunks": len(records),
            "pages": sum(d.page_count for d in docs),
            "rules": len(rules),
            "rules_by_modality": dict(Counter(r.modality.value for r in rules)),
            "conflicts_by_severity": dict(Counter(c.severity.value for c in self.conflicts)),
            "conflicts_by_topic": dict(Counter(c.topic for c in self.conflicts)),
            "doc_types": dict(Counter(d.doc_type for d in docs if d.id in latest)),
            "formats": dict(Counter(d.file_format for d in docs)),
            "topics": dict(Counter(t for d in docs if d.id in latest for t in (d.topics or []))),
            "injection_flagged_chunks": flagged,
        }
