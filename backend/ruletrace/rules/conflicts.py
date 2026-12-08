"""Policy conflict detection over extracted rules.

Pipeline
1. Candidate generation: rule pairs from *different* documents that share a
   fine-grained topic (or, outside the topic taxonomy, are near-paraphrases).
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
import re
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from ruletrace.retrieval.index import ChunkRecord
from ruletrace.rules.extraction import CONTRASTS, Modality, Quantity, Rule, extract_rules
from ruletrace.text import jaccard

# Minimum word overlap (Jaccard, after stop-word removal) for two rules on the same
# topic to be compared. An obligation and a prohibition only clash when they talk
# about the same action, so that pair needs much higher overlap.
MIN_TOKEN_OVERLAP_NUMERIC = 0.25
MIN_TOKEN_OVERLAP_MODALITY = 0.15
MIN_TOKEN_OVERLAP_OBLIGATION_PROHIBITION = 0.5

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


def _numeric_conflict(a: Rule, b: Rule) -> tuple[Quantity, Quantity] | None:
    for qa in a.quantities:
        for qb in b.quantities:
            if qa.dimension != qb.dimension or qa.bound != qb.bound:
                continue
            if abs(qa.normalised - qb.normalised) > 1e-9:
                return qa, qb
    return None


def _describe(rule: Rule) -> str:
    r = rule.record
    return f"{r.doc_code} v{r.version} §{r.clause_id}"


def _shared_topic(a: Rule, b: Rule) -> str | None:
    shared = sorted(a.topics & b.topics)
    return shared[0] if shared else None


def compare_rules(a: Rule, b: Rule) -> ConflictFinding | None:
    if a.record.document_id == b.record.document_id:
        return None
    if a.record.doc_code and a.record.doc_code == b.record.doc_code:
        return None  # different versions of one document: handled by version comparison
    topic = _shared_topic(a, b)
    overlap = jaccard(a.content_tokens, b.content_tokens)
    if topic is None:
        if overlap < 0.6:
            return None
        topic = "similar_wording"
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


def detect_conflicts(records: list[ChunkRecord], latest_only: bool = True) -> list[ConflictFinding]:
    pool = [r for r in records if r.is_latest or not latest_only]
    rules = [rule for record in pool for rule in extract_rules(record)]
    precedence_docs = {r.doc_code for r in pool if r.doc_code and _PRECEDENCE_RE.search(r.text)}
    findings: dict[frozenset[str], ConflictFinding] = {}
    for a, b in itertools.combinations(rules, 2):
        finding = compare_rules(a, b)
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
