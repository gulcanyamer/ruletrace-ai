from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ruletrace.api.deps import get_service
from ruletrace.api.schemas import (
    AnswerOut,
    AskRequest,
    AssessmentOut,
    ChunkOut,
    ClauseChangeOut,
    ConflictOut,
    DiffSegmentOut,
    DocumentOut,
    GraphEdgeOut,
    GraphNodeOut,
    GraphOut,
    RuleOut,
    ScenarioOut,
    ScenarioRequest,
    SearchHitOut,
    SearchRequest,
    SearchResponse,
    VersionComparisonOut,
    VersionFamilyOut,
    VersionOut,
)
from ruletrace.services import RuleTraceService

router = APIRouter(prefix="/api", tags=["analysis"])
Service = Annotated[RuleTraceService, Depends(get_service)]


@router.post("/search", response_model=SearchResponse)
def search(req: SearchRequest, service: Service) -> SearchResponse:
    """Retrieve chunks with BM25, dense or hybrid (RRF) search. Scores are ranking signals only."""
    r = service.search(req.query, req.method, req.k, req.filters.to_domain(), req.rerank)
    return SearchResponse(
        query=req.query,
        language=r.query.language,
        expansions=r.query.expansions,
        method=r.method,
        reranked=r.reranked,
        latency_ms=r.latency_ms,
        hits=[SearchHitOut.of(h) for h in r.hits],
    )


@router.post("/ask", response_model=AnswerOut)
def ask(req: AskRequest, service: Service) -> AnswerOut:
    """Answer a question with cited, verified evidence, or abstain when evidence is insufficient."""
    return AnswerOut.of(service.ask(req.question, req.method, req.filters.to_domain(), req.use_llm))


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
def get_chunk(chunk_id: str, service: Service) -> ChunkOut:
    return ChunkOut.of(service.get_chunk(chunk_id))


@router.get("/rules", response_model=list[RuleOut])
def list_rules(service: Service, latest_only: bool = True) -> list[RuleOut]:
    return [RuleOut.of(r) for r in service.rules(latest_only)]


@router.get("/conflicts", response_model=list[ConflictOut])
def list_conflicts(service: Service, include_superseded: bool = False) -> list[ConflictOut]:
    return [ConflictOut.of(c) for c in service.conflict_findings(include_superseded)]


@router.get("/versions", response_model=list[VersionFamilyOut])
def version_families(service: Service) -> list[VersionFamilyOut]:
    return [
        VersionFamilyOut(
            doc_code=f["doc_code"],
            title=f["title"],
            versions=[
                VersionOut(
                    document_id=d.id,
                    version=d.version,
                    effective_date=d.effective_date,
                    status=d.status,
                    is_latest=d.id in f["latest"],
                )
                for d in f["documents"]
            ],
        )
        for f in service.version_families()
    ]


@router.get("/versions/compare", response_model=VersionComparisonOut)
def compare_versions(
    service: Service,
    from_id: Annotated[str, Query(alias="from")],
    to_id: Annotated[str, Query(alias="to")],
) -> VersionComparisonOut:
    old, new, changes = service.compare(from_id, to_id)
    _, latest = service.list_documents()
    summary: dict[str, int] = {}
    for c in changes:
        summary[c.kind.value] = summary.get(c.kind.value, 0) + 1
    return VersionComparisonOut(
        doc_code=new.doc_code,
        from_document=DocumentOut.of(old, latest),
        to_document=DocumentOut.of(new, latest),
        summary=summary,
        changes=[
            ClauseChangeOut(
                kind=c.kind.value,
                old=ChunkOut.of(c.old) if c.old else None,
                new=ChunkOut.of(c.new) if c.new else None,
                similarity=c.similarity,
                diff=[DiffSegmentOut(op=d.op, text=d.text) for d in c.diff],
                notes=c.notes,
            )
            for c in changes
        ],
    )


@router.post("/scenarios/analyze", response_model=ScenarioOut)
def analyze_scenario(req: ScenarioRequest, service: Service) -> ScenarioOut:
    """Check a described situation against the current policies (decision support only)."""
    r = service.simulate(req.scenario)
    f = r.facets
    facets = {
        "device": f.device,
        "location": f.location,
        "data_classes": sorted(f.data_classes),
        "actions": sorted(f.actions),
        "vpn": f.vpn,
        "approval": f.approval,
        "mdm_enrolled": f.mdm,
        "public_wifi": f.public_wifi,
        "external_ai_tool": f.external_ai,
        "duration_days": f.duration_days,
    }
    return ScenarioOut(
        scenario=r.scenario,
        outcome=r.outcome.value,
        summary=r.summary,
        facets=facets,
        assessments=[
            AssessmentOut(
                status=a.status.value,
                explanation=a.explanation,
                unknowns=a.unknowns,
                rule=RuleOut.of(a.rule),
            )
            for a in r.assessments
        ],
        conflicts=[ConflictOut.of(c) for c in r.conflicts],
        missing_information=r.missing_information,
        risk_indicators=r.risk_indicators,
        next_steps=r.next_steps,
        disclaimer=r.disclaimer,
    )


@router.get("/graph", response_model=GraphOut)
def graph(service: Service) -> GraphOut:
    g = service.graph()
    return GraphOut(
        nodes=[
            GraphNodeOut(**{k: getattr(n, k) for k in GraphNodeOut.model_fields}) for n in g.nodes
        ],
        edges=[
            GraphEdgeOut(**{k: getattr(e, k) for k in GraphEdgeOut.model_fields}) for e in g.edges
        ],
    )


@router.get("/documents/{doc_id}/rules", response_model=list[RuleOut], tags=["documents"])
def document_rules(doc_id: str, service: Service) -> list[RuleOut]:
    from ruletrace.rules.extraction import extract_rules

    return [RuleOut.of(r) for rec in service.document_records(doc_id) for r in extract_rules(rec)]


__all__ = ["router", "DocumentOut"]
