"""Document relationship graph: references, versions, shared topics and conflicts."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ruletrace.retrieval.index import ChunkRecord
from ruletrace.rules.conflicts import ConflictFinding, Severity
from ruletrace.storage.models import DocumentRow


@dataclass(slots=True)
class GraphNode:
    id: str
    doc_code: str | None
    title: str
    version: str | None
    doc_type: str
    status: str | None
    is_latest: bool
    topics: list[str]
    conflict_count: int = 0


@dataclass(slots=True)
class GraphEdge:
    id: str
    source: str
    target: str
    kind: str  # 'references' | 'supersedes' | 'conflict' | 'shared_topic'
    label: str
    weight: float = 1.0
    details: list[str] = field(default_factory=list)


@dataclass(slots=True)
class DocumentGraph:
    nodes: list[GraphNode]
    edges: list[GraphEdge]


def build_graph(
    documents: list[DocumentRow],
    latest_ids: set[str],
    conflicts: list[ConflictFinding],
    records: list[ChunkRecord] | None = None,
) -> DocumentGraph:
    latest_by_code = {d.doc_code: d for d in documents if d.id in latest_ids and d.doc_code}
    nodes = {
        d.id: GraphNode(
            d.id,
            d.doc_code,
            d.title,
            d.version,
            d.doc_type,
            d.status,
            d.id in latest_ids,
            list(d.topics or []),
        )
        for d in documents
    }
    edges: list[GraphEdge] = []

    # Cross-references (header "Related Documents" and inline mentions) point to the latest version.
    for d in documents:
        if d.id not in latest_ids:
            continue
        targets = dict.fromkeys([*(d.related_codes or []), *(d.referenced_codes or [])])
        for code in targets:
            target = latest_by_code.get(code)
            if target and target.id != d.id:
                inline = code in (d.referenced_codes or [])
                edges.append(
                    GraphEdge(
                        f"ref:{d.id}:{target.id}",
                        d.id,
                        target.id,
                        "references",
                        "cites in text" if inline else "related document",
                    )
                )

    # Version chains.
    by_code: dict[str, list[DocumentRow]] = defaultdict(list)
    for d in documents:
        if d.doc_code:
            by_code[d.doc_code].append(d)
    for versions in by_code.values():
        versions.sort(
            key=lambda x: (x.effective_date is not None, x.effective_date, x.version or "")
        )
        for older, newer in zip(versions, versions[1:], strict=False):
            edges.append(
                GraphEdge(
                    f"ver:{newer.id}:{older.id}",
                    newer.id,
                    older.id,
                    "supersedes",
                    f"v{newer.version} supersedes v{older.version}",
                )
            )

    # Conflicts aggregated per document pair.
    pair_conflicts: dict[tuple[str, str], list[ConflictFinding]] = defaultdict(list)
    for c in conflicts:
        a, b = sorted([c.rule_a.record.document_id, c.rule_b.record.document_id])
        pair_conflicts[(a, b)].append(c)
        for doc_id in (a, b):
            if doc_id in nodes:
                nodes[doc_id].conflict_count += 1
    for (a, b), items in pair_conflicts.items():
        hard = sum(1 for c in items if c.severity == Severity.CONTRADICTION)
        edges.append(
            GraphEdge(
                f"conf:{a}:{b}",
                a,
                b,
                "conflict",
                f"{len(items)} potential conflict(s)"
                + (f", {hard} contradiction(s)" if hard else ""),
                float(len(items)),
                [
                    f"{c.rule_a.record.citation_label} vs {c.rule_b.record.citation_label}"
                    for c in items
                ],
            )
        )

    # Shared topics between current documents (only when not already linked).
    linked = {frozenset((e.source, e.target)) for e in edges}
    current = [d for d in documents if d.id in latest_ids]
    for i, a in enumerate(current):
        for b in current[i + 1 :]:
            shared = sorted(set(a.topics or []) & set(b.topics or []))
            if len(shared) >= 2 and frozenset((a.id, b.id)) not in linked:
                edges.append(
                    GraphEdge(
                        f"topic:{a.id}:{b.id}",
                        a.id,
                        b.id,
                        "shared_topic",
                        ", ".join(shared),
                        float(len(shared)),
                    )
                )
    return DocumentGraph(list(nodes.values()), edges)
