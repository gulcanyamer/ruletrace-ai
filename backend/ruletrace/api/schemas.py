"""Pydantic request/response models and converters from domain objects."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ruletrace.generation.answerer import Answer
from ruletrace.retrieval.index import ChunkRecord, RetrievalMethod, SearchFilters, SearchHit
from ruletrace.rules.conflicts import ConflictFinding
from ruletrace.rules.extraction import Rule
from ruletrace.security import MAX_QUESTION_CHARS, sanitize_question
from ruletrace.storage.models import DocumentRow

DISCLAIMER = (
    "RuleTrace provides decision support based on the uploaded documents. "
    "It is not legal advice or an official compliance decision."
)


# ---------------------------------------------------------------- documents


class DocumentOut(BaseModel):
    id: str
    doc_code: str | None
    title: str
    version: str | None
    effective_date: date | None
    status: str | None
    owner: str | None
    supersedes: str | None
    doc_type: str
    doc_type_reason: str
    topics: list[str]
    related_codes: list[str]
    referenced_codes: list[str]
    filename: str
    file_format: str
    size_bytes: int
    page_count: int
    word_count: int
    chunk_count: int
    is_latest: bool
    is_demo: bool
    synthetic_notice: bool
    near_duplicate_of: str | None
    near_duplicate_score: float | None
    uploaded_at: datetime

    @classmethod
    def of(cls, d: DocumentRow, latest: set[str]) -> DocumentOut:
        return cls(
            id=d.id,
            doc_code=d.doc_code,
            title=d.title,
            version=d.version,
            effective_date=d.effective_date,
            status=d.status,
            owner=d.owner,
            supersedes=d.supersedes,
            doc_type=d.doc_type,
            doc_type_reason=d.doc_type_reason,
            topics=list(d.topics or []),
            related_codes=list(d.related_codes or []),
            referenced_codes=list(d.referenced_codes or []),
            filename=d.filename,
            file_format=d.file_format,
            size_bytes=d.size_bytes,
            page_count=d.page_count,
            word_count=d.word_count,
            chunk_count=len(d.chunks),
            is_latest=d.id in latest,
            is_demo=d.is_demo,
            synthetic_notice=d.synthetic_notice,
            near_duplicate_of=d.near_duplicate_of,
            near_duplicate_score=d.near_duplicate_score,
            uploaded_at=d.uploaded_at,
        )


class ChunkOut(BaseModel):
    id: str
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
    clause_id: str | None
    section_number: str | None
    section_title: str | None
    page_start: int
    page_end: int
    text: str
    citation_label: str
    injection_flags: list[str]

    @classmethod
    def of(cls, r: ChunkRecord) -> ChunkOut:
        return cls(
            id=r.chunk_id,
            document_id=r.document_id,
            doc_code=r.doc_code,
            doc_title=r.doc_title,
            doc_type=r.doc_type,
            version=r.version,
            effective_date=r.effective_date,
            status=r.status,
            is_latest=r.is_latest,
            filename=r.filename,
            file_format=r.file_format,
            clause_id=r.clause_id,
            section_number=r.section_number,
            section_title=r.section_title,
            page_start=r.page_start,
            page_end=r.page_end,
            text=r.text,
            citation_label=r.citation_label,
            injection_flags=list(r.injection_flags),
        )


class DocumentDetailOut(DocumentOut):
    chunks: list[ChunkOut]


class UploadResultOut(BaseModel):
    filename: str
    status: Literal["ingested", "rejected"]
    document: DocumentOut | None = None
    warnings: list[str] = []
    error: str | None = None


# ---------------------------------------------------------------- search & ask


class FiltersIn(BaseModel):
    doc_codes: list[str] | None = None
    doc_types: list[str] | None = None
    latest_only: bool = True

    def to_domain(self) -> SearchFilters:
        return SearchFilters(self.doc_codes or None, self.doc_types or None, self.latest_only)


class _QuestionMixin(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, v, info):  # noqa: ANN001
        if info.field_name in ("query", "question", "scenario") and isinstance(v, str):
            return sanitize_question(v)
        return v


class SearchRequest(_QuestionMixin):
    query: str = Field(min_length=2, max_length=MAX_QUESTION_CHARS)
    method: RetrievalMethod = RetrievalMethod.HYBRID
    k: int = Field(default=8, ge=1, le=30)
    filters: FiltersIn = FiltersIn()
    rerank: bool = False


class SearchHitOut(BaseModel):
    chunk: ChunkOut
    rank: int
    score: float = Field(
        description="Fusion or method score used for ranking. Not a probability of correctness."
    )
    bm25_score: float | None
    dense_score: float | None = Field(
        description="Cosine similarity of embeddings. Not a probability."
    )
    bm25_rank: int | None
    dense_rank: int | None
    rerank_score: float | None

    @classmethod
    def of(cls, h: SearchHit) -> SearchHitOut:
        return cls(
            chunk=ChunkOut.of(h.record),
            rank=h.rank,
            score=h.score,
            bm25_score=h.bm25_score,
            dense_score=h.dense_score,
            bm25_rank=h.bm25_rank,
            dense_rank=h.dense_rank,
            rerank_score=h.rerank_score,
        )


class SearchResponse(BaseModel):
    query: str
    language: str
    expansions: list[str]
    method: RetrievalMethod
    reranked: bool
    latency_ms: float
    hits: list[SearchHitOut]


class AskRequest(_QuestionMixin):
    question: str = Field(min_length=2, max_length=MAX_QUESTION_CHARS)
    method: RetrievalMethod = RetrievalMethod.HYBRID
    filters: FiltersIn = FiltersIn()
    use_llm: bool = True


class QuantityOut(BaseModel):
    value: float
    unit: str
    bound: str
    text: str


class RuleOut(BaseModel):
    rule_id: str
    sentence: str
    modality: str
    quantities: list[QuantityOut]
    conditions: list[str]
    scope: list[str]
    data_classes: list[str]
    topics: list[str]
    chunk: ChunkOut

    @classmethod
    def of(cls, r: Rule) -> RuleOut:
        return cls(
            rule_id=r.rule_id,
            sentence=r.sentence,
            modality=r.modality.value,
            quantities=[
                QuantityOut(value=q.value, unit=q.unit, bound=q.bound, text=q.text)
                for q in r.quantities
            ],
            conditions=r.conditions,
            scope=sorted(r.scope),
            data_classes=sorted(r.data_classes),
            topics=sorted(r.topics),
            chunk=ChunkOut.of(r.record),
        )


class ConflictOut(BaseModel):
    id: str
    severity: str
    conflict_type: str
    topic: str
    explanation: str
    reasons: list[str]
    precedence_note: str | None
    newer_rule_id: str | None
    rule_a: RuleOut
    rule_b: RuleOut

    @classmethod
    def of(cls, c: ConflictFinding) -> ConflictOut:
        return cls(
            id=c.id,
            severity=c.severity.value,
            conflict_type=c.conflict_type.value,
            topic=c.topic,
            explanation=c.explanation,
            reasons=c.reasons,
            precedence_note=c.precedence_note,
            newer_rule_id=c.newer_rule_id,
            rule_a=RuleOut.of(c.rule_a),
            rule_b=RuleOut.of(c.rule_b),
        )


class CitationOut(BaseModel):
    source_id: str
    quote: str
    verified: bool
    chunk: ChunkOut


class EvidenceOut(BaseModel):
    source_id: str
    role: str
    hit: SearchHitOut


class AnswerOut(BaseModel):
    question: str
    language: str
    status: str
    answer: str
    citations: list[CitationOut]
    evidence: list[EvidenceOut]
    conflicts: list[ConflictOut]
    warnings: list[str]
    missing_information: str | None
    mode: str
    method: str
    query_expansions: list[str]
    abstention_signals: dict[str, float]
    latency_ms: float
    timings: dict[str, float]
    disclaimer: str = DISCLAIMER

    @classmethod
    def of(cls, a: Answer) -> AnswerOut:
        return cls(
            question=a.question,
            language=a.query.language,
            status=a.status.value,
            answer=a.text,
            citations=[
                CitationOut(
                    source_id=c.source_id,
                    quote=c.quote,
                    verified=c.verified,
                    chunk=ChunkOut.of(c.record),
                )
                for c in a.citations
            ],
            evidence=[
                EvidenceOut(source_id=e.source_id, role=e.role, hit=SearchHitOut.of(e.hit))
                for e in a.evidence
            ],
            conflicts=[ConflictOut.of(c.finding) for c in a.conflicts],
            warnings=a.warnings,
            missing_information=a.missing_information,
            mode=a.mode,
            method=a.method.value,
            query_expansions=a.query.expansions,
            abstention_signals=a.abstention_signals,
            latency_ms=a.latency_ms,
            timings=a.timings,
        )


# ---------------------------------------------------------------- versions, scenario, graph


class VersionOut(BaseModel):
    document_id: str
    version: str | None
    effective_date: date | None
    status: str | None
    is_latest: bool


class VersionFamilyOut(BaseModel):
    doc_code: str
    title: str
    versions: list[VersionOut]


class DiffSegmentOut(BaseModel):
    op: str
    text: str


class ClauseChangeOut(BaseModel):
    kind: str
    old: ChunkOut | None
    new: ChunkOut | None
    similarity: float
    diff: list[DiffSegmentOut]
    notes: list[str]


class VersionComparisonOut(BaseModel):
    doc_code: str | None
    from_document: DocumentOut
    to_document: DocumentOut
    summary: dict[str, int]
    changes: list[ClauseChangeOut]


class ScenarioRequest(_QuestionMixin):
    scenario: str = Field(min_length=10, max_length=MAX_QUESTION_CHARS)


class AssessmentOut(BaseModel):
    status: str
    explanation: str
    unknowns: list[str]
    rule: RuleOut


class ScenarioOut(BaseModel):
    scenario: str
    outcome: str
    summary: str
    facets: dict
    assessments: list[AssessmentOut]
    conflicts: list[ConflictOut]
    missing_information: list[str]
    risk_indicators: list[str]
    next_steps: list[str]
    disclaimer: str


class GraphNodeOut(BaseModel):
    id: str
    doc_code: str | None
    title: str
    version: str | None
    doc_type: str
    status: str | None
    is_latest: bool
    topics: list[str]
    conflict_count: int


class GraphEdgeOut(BaseModel):
    id: str
    source: str
    target: str
    kind: str
    label: str
    weight: float
    details: list[str]


class GraphOut(BaseModel):
    nodes: list[GraphNodeOut]
    edges: list[GraphEdgeOut]


class SystemInfoOut(BaseModel):
    version: str
    embedding_backend: str
    embedding_model: str
    reranker: str
    llm_provider: str
    llm_model: str | None
    sends_data_externally: bool
    privacy_notice: str
    read_only: bool
    max_upload_mb: int
    supported_formats: list[str]
