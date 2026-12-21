"""Policy conflict detection over extracted rules.

Pipeline
1. Candidate generation: rule pairs from *different* documents that share a
   fine-grained topic, or, outside the topic taxonomy, talk about the same
   subject. Subject similarity is an IDF-weighted Jaccard overlap of the rules'
   main clauses (conditions removed), with IDF computed over the rules being
   compared, so words every rule uses ('employees', 'company') count little.
   This path needs no hand-written vocabulary, which matters for documents
   whose wording the topic list never anticipated.
2. Compatibility filters: rules about disjoint data classes are not compared.
3. Classification with explicit, explainable checks:
   - numeric mismatch: same quantity dimension and bound type, different value
   - modality opposition: obligation vs exemption, obligation vs prohibition,
     prohibition vs permission
4. Severity:
   - "contradiction": following one rule can violate the other as written
   - "needs_review": the rules collide but a condition, exception or narrower
     scope might reconcile them; a person has to decide

Versions of the same document are not compared here (see versions.py).
Findings are decision support for a policy owner, not a legal determination.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from ruletrace.retrieval.embeddings import Embedder
from ruletrace.retrieval.index import ChunkRecord
from ruletrace.rules.extraction import CONTRASTS, Modality, Quantity, Rule, extract_rules
from ruletrace.text import jaccard

# Minimum word overlap (Jaccard, after stop-word removal) for two rules on the same
# topic to be compared. An obligation and a prohibition only clash when they talk
# about the same action, so that pair needs much higher overlap.
MIN_TOKEN_OVERLAP_NUMERIC = 0.25
MIN_TOKEN_OVERLAP_MODALITY = 0.15
MIN_TOKEN_OVERLAP_OBLIGATION_PROHIBITION = 0.5
# Two rules without a shared topic are compared when their main clauses are
# related: IDF-weighted word overlap >= MIN_SUBJECT_SIMILARITY, or embedding cosine
# >= MIN_SEMANTIC_SIMILARITY. Chosen on the development corpora (demo and the
# former held-out set), with and without the topic list; see docs/evaluation.md.
MIN_SUBJECT_SIMILARITY = 0.4
MIN_SEMANTIC_SIMILARITY = 0.7

_DOC_TYPE_PRECEDENCE = {
    "policy": 4,
    "standard": 3,
    "procedure": 2,
    "schedule": 2,
    "guideline": 1,
    "handbook": 1,
}
_PRECEDENCE_RE = re.compile(r"takes precedence|prevails|overrides", re.I)


class Severity(StrEnum):
    CONTRADICTION = "contradiction"
    NEEDS_REVIEW = "needs_review"


class ConflictType(StrEnum):
    NUMERIC_MISMATCH = "numeric_mismatch"
    MODALITY_OPPOSITION = "modality_opposition"
    CONDITIONAL_EXCEPTION = "conditional_exception"
    SCOPE_OVERLAP = "scope_overlap"


@dataclass(slots=True)
class ConflictFinding:
    id: str
    rule_a: Rule
    rule_b: Rule
    severity: Severity
    conflict_type: ConflictType
    topic: str
    explanation: str
    reasons: list[str] = field(default_factory=list)
    newer_rule_id: str | None = None
    precedence_note: str | None = None

    @property
    def pair_key(self) -> frozenset[str]:
        return frozenset({self.rule_a.record.clause_key, self.rule_b.record.clause_key})


def _effective_modality(rule: Rule, other: Rule) -> Modality:
    """Turn 'must use company-managed devices' into an implicit prohibition of personal devices
    when compared with a rule about personal devices."""
    if rule.modality == Modality.OBLIGATION:
        for required, contrasted in CONTRASTS:
            if required in rule.sentence.lower() and contrasted in other.sentence.lower():
                return Modality.PROHIBITION
    return rule.modality


_OPPOSED = {
    frozenset({Modality.OBLIGATION, Modality.EXEMPTION}),
    frozenset({Modality.OBLIGATION, Modality.PROHIBITION}),
    frozenset({Modality.PROHIBITION, Modality.PERMISSION}),
}


def _quantities_clash(qa: Quantity, qb: Quantity) -> bool:
    """Two values for the same kind of requirement that cannot both be met.

    Same bound type and a different value always clash ('at least 12' vs 'at least
    14'). A plain value clashes with a bound it falls outside of ('1 year' vs 'at
    least 2 years', '15 minutes' vs 'no more than 5 minutes').
    """
    if qa.dimension != qb.dimension:
        return False
    va, vb = qa.normalised, qb.normalised
    if abs(va - vb) <= 1e-9:
        return False
    if qa.bound == qb.bound:
        return True
    bounds = {qa.bound, qb.bound}
    if "exact" not in bounds or "period" in bounds:
        return False
    exact, bounded = (va, qb) if qa.bound == "exact" else (vb, qa)
    return (bounded.bound == "min" and exact < bounded.normalised) or (
        bounded.bound == "max" and exact > bounded.normalised
    )


def _numeric_conflict(a: Rule, b: Rule) -> tuple[Quantity, Quantity] | None:
    for qa in a.quantities:
        for qb in b.quantities:
            if _quantities_clash(qa, qb):
                return qa, qb
    return None


def _describe(rule: Rule) -> str:
    r = rule.record
    return f"{r.doc_code} v{r.version} §{r.clause_id}"


def _shared_topic(a: Rule, b: Rule) -> str | None:
    shared = sorted(a.topics & b.topics)
    return shared[0] if shared else None


def subject_weights(rules: Iterable[Rule]) -> dict[str, float]:
    """Smoothed inverse document frequency of subject tokens, counted over rules."""
    rules = list(rules)
    df = Counter(t for rule in rules for t in rule.subject_tokens)
    n = len(rules)
    return {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}


def subject_similarity(a: Rule, b: Rule, weights: Mapping[str, float] | None = None) -> float:
    """Weighted Jaccard overlap of two rules' main clauses (1.0 weight for unseen tokens)."""
    sa, sb = a.subject_tokens, b.subject_tokens
    if not sa or not sb:
        return 0.0
    w = weights or {}
    union = sum(w.get(t, 1.0) for t in sa | sb)
    return sum(w.get(t, 1.0) for t in sa & sb) / union


def compare_rules(
    a: Rule,
    b: Rule,
    weights: Mapping[str, float] | None = None,
    semantic: float | None = None,
) -> ConflictFinding | None:
    """Compare two rules. ``weights`` are subject-token IDF weights and ``semantic``
    the embedding cosine of the two main clauses; both are optional and only used
    for rules that share no topic."""
    if a.record.document_id == b.record.document_id:
        return None
    if a.record.doc_code and a.record.doc_code == b.record.doc_code:
        return None  # different versions of one document: handled by version comparison
    topic = _shared_topic(a, b)
    overlap = jaccard(a.content_tokens, b.content_tokens)
    if topic is None:
        if overlap >= 0.6:
            topic = "similar_wording"
        else:
            related = max(
                subject_similarity(a, b, weights) / MIN_SUBJECT_SIMILARITY,
                (semantic or 0.0) / MIN_SEMANTIC_SIMILARITY,
            )
            if related < 1.0:
                return None
            topic = "similar_subject"
            # The subject check above replaces the word-overlap gates below, which
            # were calibrated for rules that already share a topic.
            # Obligation vs prohibition still needs the stricter overlap.
            overlap = max(overlap, MIN_TOKEN_OVERLAP_NUMERIC, MIN_TOKEN_OVERLAP_MODALITY)
    if a.data_classes and b.data_classes and not (a.data_classes & b.data_classes):
        return None  # e.g. a rule about Internal data vs a rule about Confidential data

    reasons: list[str] = []
    conflict_type: ConflictType | None = None
    severity = Severity.CONTRADICTION

    numeric = _numeric_conflict(a, b)
    if numeric and overlap >= MIN_TOKEN_OVERLAP_NUMERIC:
        qa, qb = numeric
        conflict_type = ConflictType.NUMERIC_MISMATCH
        reasons.append(f"Different values for the same requirement: '{qa.text}' vs '{qb.text}'.")
        if qa.bound in ("min", "max"):
            reasons.append(
                "Both rules set a "
                + ("minimum" if qa.bound == "min" else "maximum")
                + "; someone who follows the less strict rule can violate the stricter one."
            )
    else:
        ma, mb = _effective_modality(a, b), _effective_modality(b, a)
        pair = frozenset({ma, mb})
        needed = (
            MIN_TOKEN_OVERLAP_OBLIGATION_PROHIBITION
            if pair == frozenset({Modality.OBLIGATION, Modality.PROHIBITION})
            and ma == a.modality
            and mb == b.modality
            else MIN_TOKEN_OVERLAP_MODALITY
        )
        if pair in _OPPOSED and overlap >= needed:
            conflict_type = ConflictType.MODALITY_OPPOSITION
            reasons.append(
                f"Opposing requirements: {ma.value} in {_describe(a)} vs {mb.value} in {_describe(b)}."
            )
            permissive = a if ma in (Modality.PERMISSION, Modality.EXEMPTION) else b
            if permissive.is_conditional and permissive.modality == Modality.PERMISSION:
                severity = Severity.NEEDS_REVIEW
                conflict_type = ConflictType.CONDITIONAL_EXCEPTION
                reasons.append(
                    f"The permission is conditional ('{permissive.conditions[0]}'); it may be an "
                    "intended exception to the other rule, which does not mention it."
                )
            elif permissive.is_conditional:
                reasons.append(
                    f"The exemption only lifts the requirement in a special case "
                    f"('{permissive.conditions[0]}'); in the normal case the rules still disagree."
                )
    if conflict_type is None:
        return None

    if a.scope != b.scope and (a.scope ^ b.scope) - {"personal_data"}:
        narrower = a if len(a.scope) > len(b.scope) else b
        extra = sorted(narrower.scope - (b.scope if narrower is a else a.scope))
        if (
            extra
            and severity == Severity.CONTRADICTION
            and conflict_type != ConflictType.NUMERIC_MISMATCH
        ):
            severity = Severity.NEEDS_REVIEW
            conflict_type = ConflictType.SCOPE_OVERLAP
            reasons.append(
                f"{_describe(narrower)} applies only in a narrower situation ({', '.join(extra)}); "
                "it may be a deliberate special case."
            )

    newer = _newer(a, b)
    explanation = _explain(a, b, conflict_type, severity)
    finding_id = hashlib.sha1("|".join(sorted([a.rule_id, b.rule_id])).encode()).hexdigest()[:12]
    return ConflictFinding(
        id=finding_id,
        rule_a=a,
        rule_b=b,
        severity=severity,
        conflict_type=conflict_type,
        topic=topic,
        explanation=explanation,
        reasons=reasons,
        newer_rule_id=newer.rule_id if newer else None,
        precedence_note=None,
    )


def _newer(a: Rule, b: Rule) -> Rule | None:
    da, db = a.record.effective_date or date.min, b.record.effective_date or date.min
    if da == db:
        return None
    return a if da > db else b


def _explain(a: Rule, b: Rule, conflict_type: ConflictType, severity: Severity) -> str:
    verdict = (
        "These rules contradict each other as written."
        if severity == Severity.CONTRADICTION
        else "These rules may conflict; a policy owner should confirm the intended behaviour."
    )
    return f"{_describe(a)} and {_describe(b)}: {verdict}"


def _precedence_note(a: Rule, b: Rule, precedence_docs: set[str]) -> str | None:
    notes = []
    for rule in (a, b):
        if rule.record.doc_code in precedence_docs:
            notes.append(
                f"{rule.record.doc_code} states that it takes precedence over subordinate standards."
            )
    ra = _DOC_TYPE_PRECEDENCE.get(a.record.doc_type, 0)
    rb = _DOC_TYPE_PRECEDENCE.get(b.record.doc_type, 0)
    if ra != rb:
        higher = a if ra > rb else b
        notes.append(
            f"By document type, the {higher.record.doc_type} ({higher.record.doc_code}) usually "
            "ranks higher. This is a heuristic suggestion, not a ruling."
        )
    return " ".join(notes) or None


def detect_conflicts(
    records: list[ChunkRecord], latest_only: bool = True, embedder: Embedder | None = None
) -> list[ConflictFinding]:
    pool = [r for r in records if r.is_latest or not latest_only]
    rules = [rule for record in pool for rule in extract_rules(record)]
    precedence_docs = {r.doc_code for r in pool if r.doc_code and _PRECEDENCE_RE.search(r.text)}
    weights = subject_weights(rules)
    vectors = embedder.encode([r.main_clause for r in rules]) if embedder and rules else None
    findings: dict[frozenset[str], ConflictFinding] = {}
    for (i, a), (j, b) in itertools.combinations(enumerate(rules), 2):
        semantic = float(vectors[i] @ vectors[j]) if vectors is not None else None
        finding = compare_rules(a, b, weights, semantic)
        if finding is None:
            continue
        finding.precedence_note = _precedence_note(a, b, precedence_docs)
        key = finding.pair_key
        # Keep one finding per clause pair; prefer contradictions over review items.
        if key not in findings or (
            finding.severity == Severity.CONTRADICTION
            and findings[key].severity != Severity.CONTRADICTION
        ):
            findings[key] = finding
    order = {Severity.CONTRADICTION: 0, Severity.NEEDS_REVIEW: 1}
    return sorted(findings.values(), key=lambda f: (order[f.severity], f.topic, f.id))
