"""Evidence-based question answering.

Flow: analyse query -> hybrid retrieval -> drop untrusted chunks -> decide
whether the evidence is sufficient (abstention) -> compose an answer
(extractive by default, or with an LLM) -> verify every quotation against its
source -> attach supporting and conflicting evidence.

Retrieval scores are exposed only as ranks and raw method scores. They are
never presented as the probability that an answer is correct.
"""

from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field
from enum import StrEnum

from ruletrace.generation.llm import LLMClient
from ruletrace.generation.prompts import ANSWER_SYSTEM_PROMPT, build_answer_prompt
from ruletrace.retrieval.index import (
    ChunkRecord,
    RetrievalMethod,
    SearchFilters,
    SearchHit,
    SearchIndex,
)
from ruletrace.retrieval.query import VERSION_HINT_RE, AnalyzedQuery, analyze_query
from ruletrace.rules.conflicts import ConflictFinding
from ruletrace.rules.extraction import SYNONYMS
from ruletrace.security import detect_injection
from ruletrace.text import quote_in_text, split_sentences, tokenize

logger = logging.getLogger(__name__)

# Words that frame a question but carry no topical content.
_QUESTION_WORDS = {
    "how",
    "what",
    "when",
    "which",
    "who",
    "why",
    "where",
    "often",
    "long",
    "many",
    "much",
    "does",
    "do",
    "allowed",
    "can",
    "need",
    "employee",
    "company",
    "policy",
    "rule",
    "say",
    "according",
    "quillon",
    "kaç",
    "nedir",
    "nasıl",
    "hangi",
    "ne",
    "zaman",
    "gerekir",
    "gerekiyor",
    "mı",
    "mi",
    "mu",
    "mü",
    "çalışan",
    "çalışanlar",
    "şirket",
    "politika",
    "politikası",
    "göre",
    "kadar",
    "olmalı",
    "olmalıdır",
    "midir",
    "mıdır",
    "var",
    "yok",
}


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    CONFLICTING = "conflicting_evidence"
    ABSTAINED = "insufficient_evidence"


@dataclass(slots=True)
class Citation:
    source_id: str
    record: ChunkRecord
    quote: str
    verified: bool


@dataclass(slots=True)
class EvidenceItem:
    source_id: str
    hit: SearchHit
    role: str  # 'supporting' | 'context'


@dataclass(slots=True)
class ConflictNote:
    finding: ConflictFinding
    in_evidence: bool


@dataclass(slots=True)
class Answer:
    question: str
    query: AnalyzedQuery
    status: AnswerStatus
    text: str
    citations: list[Citation]
    evidence: list[EvidenceItem]
    conflicts: list[ConflictNote]
    warnings: list[str]
    missing_information: str | None
    mode: str
    method: RetrievalMethod
    abstention_signals: dict[str, float]
    latency_ms: float
    timings: dict[str, float] = field(default_factory=dict)


@dataclass
class AbstentionPolicy:
    min_query_term_coverage: float = 0.5
    min_dense_similarity: float = 0.35
    # A further evidence passage is cited only if it covers at least this share
    # of the query terms covered by the best passage.
    evidence_coverage_ratio: float = 1.0


def query_terms(aq: AnalyzedQuery) -> set[str]:
    """Content terms of the question (plus English expansions for Turkish questions).

    Version references ("in version 2.0", "previous version") describe document
    metadata, not clause text, so they are removed before measuring coverage.
    """
    text = VERSION_HINT_RE.sub(" ", aq.original)
    words = [w for w in tokenize(text) if w not in _QUESTION_WORDS]
    if aq.language == "tr":
        # Turkish words rarely occur in English documents; judge coverage on the expansions.
        words = [w for e in aq.expansions for w in tokenize(e) if w not in _QUESTION_WORDS]
    return set(words)


def evidence_signals(aq: AnalyzedQuery, hits: list[SearchHit], top_n: int = 3) -> dict[str, float]:
    terms = query_terms(aq)
    top_tokens = set()
    for h in hits[:top_n]:
        top_tokens.update(tokenize(h.record.index_text))
    coverage = len(terms & top_tokens) / len(terms) if terms else 0.0
    dense = max((h.dense_score or 0.0) for h in hits[:top_n]) if hits else 0.0
    return {
        "query_term_coverage": round(coverage, 3),
        "max_dense_similarity": round(dense, 3),
        "query_terms": float(len(terms)),
    }


def should_abstain(signals: dict[str, float], policy: AbstentionPolicy) -> bool:
    if signals["query_terms"] == 0:
        return True
    return (
        signals["query_term_coverage"] < policy.min_query_term_coverage
        or signals["max_dense_similarity"] < policy.min_dense_similarity
    )


class AnswerService:
    def __init__(
        self,
        index: SearchIndex,
        conflicts: list[ConflictFinding],
        llm: LLMClient | None = None,
        policy: AbstentionPolicy | None = None,
        top_k: int = 8,
        evidence_k: int = 3,
    ) -> None:
        self.index = index
        self.conflicts = conflicts
        self.llm = llm
        self.policy = policy or AbstentionPolicy()
        self.top_k = top_k
        self.evidence_k = evidence_k

    def answer(
        self,
        question: str,
        method: RetrievalMethod = RetrievalMethod.HYBRID,
        filters: SearchFilters | None = None,
        use_llm: bool = True,
    ) -> Answer:
        started = time.perf_counter()
        injected = detect_injection(question)
        aq = analyze_query(_strip_injection(question) if injected else question)
        filters = filters or SearchFilters()
        if aq.mentions_versions:
            filters.latest_only = False
        result = self.index.search(aq, method=method, k=self.top_k, filters=filters)
        warnings: list[str] = []

        if injected:
            warnings.append(
                "The question contains instruction-like text. It is treated as a question only; "
                "system rules cannot be changed from the chat."
            )
        trusted, flagged = [], []
        for h in result.hits:
            (flagged if h.record.injection_flags else trusted).append(h)
        for h in flagged:
            warnings.append(
                f"Excluded {h.record.citation_label}: it contains instruction-like text "
                f"({', '.join(h.record.injection_flags)}) and is treated as untrusted."
            )

        signals = evidence_signals(aq, trusted)
        mode = "extractive" if (self.llm is None or not use_llm) else self.llm.name
        if not trusted or should_abstain(signals, self.policy):
            return Answer(
                question=question,
                query=aq,
                status=AnswerStatus.ABSTAINED,
                text=_abstain_text(aq),
                citations=[],
                evidence=[
                    EvidenceItem(f"S{i}", h, "context") for i, h in enumerate(trusted[:3], 1)
                ],
                conflicts=[],
                warnings=warnings,
                missing_information=_missing_text(aq, signals),
                mode=mode,
                method=method,
                abstention_signals=signals,
                latency_ms=(time.perf_counter() - started) * 1000,
                timings=result.timings,
            )

        selected = self._select_evidence(aq, trusted)
        evidence = [EvidenceItem(f"S{i}", h, "supporting") for i, h in enumerate(selected, 1)]
        conflicts = self._related_conflicts(selected, trusted)

        t_gen = time.perf_counter()
        if mode != "extractive":
            text, citations, llm_abstained, missing = self._llm_answer(aq, evidence, warnings)
        else:
            text, citations, llm_abstained, missing = (
                self._extractive_answer(aq, evidence),
                None,
                False,
                None,
            )
        if citations is None:
            citations = [
                Citation(e.source_id, e.hit.record, _best_sentence(aq, e.hit.record.text), True)
                for e in evidence
            ]
            if mode != "extractive":
                mode = "extractive (LLM fallback)"
        timings = dict(result.timings, generation_ms=(time.perf_counter() - t_gen) * 1000)

        if any(not e.hit.record.is_latest for e in evidence):
            warnings.append(
                "Some evidence comes from a superseded document version; check the current version."
            )
        if llm_abstained:
            status = AnswerStatus.ABSTAINED
        elif conflicts:
            status = AnswerStatus.CONFLICTING
        else:
            status = AnswerStatus.ANSWERED
        if status == AnswerStatus.CONFLICTING:
            text += "\n\n" + _conflict_text(aq, conflicts)
        return Answer(
            question=question,
            query=aq,
            status=status,
            text=text,
            citations=citations,
            evidence=evidence,
            conflicts=conflicts,
            warnings=warnings,
            missing_information=missing,
            mode=mode,
            method=method,
            abstention_signals=signals,
            latency_ms=(time.perf_counter() - started) * 1000,
            timings=timings,
        )

    # ------------------------------------------------------------------ helpers

    def _select_evidence(self, aq: AnalyzedQuery, hits: list[SearchHit]) -> list[SearchHit]:
        """Keep the hits that actually mention the question's content terms.

        The top hit is always kept. Further hits must cover at least a set share
        (AbstentionPolicy.evidence_coverage_ratio) of the query terms covered by the
        best-covering hit, so weakly related clauses are not cited.
        """
        terms = {SYNONYMS.get(t, t) for t in query_terms(aq)}

        def cov(h: SearchHit) -> int:
            return len(terms & {SYNONYMS.get(t, t) for t in tokenize(h.record.index_text)})

        best = max((cov(h) for h in hits[:5]), default=0)
        chosen = [hits[0]]
        for h in hits[1:5]:
            if len(chosen) >= self.evidence_k:
                break
            if best and cov(h) >= max(1, math.ceil(self.policy.evidence_coverage_ratio * best)):
                chosen.append(h)
        return chosen

    def _related_conflicts(
        self, selected: list[SearchHit], hits: list[SearchHit]
    ) -> list[ConflictNote]:
        selected_ids = {h.record.chunk_id for h in selected}
        hit_ids = {h.record.chunk_id for h in hits[:5]}
        notes = []
        for f in self.conflicts:
            ids = {f.rule_a.record.chunk_id, f.rule_b.record.chunk_id}
            if ids & selected_ids:
                notes.append(ConflictNote(f, in_evidence=bool(ids <= (selected_ids | hit_ids))))
        return notes

    def _extractive_answer(self, aq: AnalyzedQuery, evidence: list[EvidenceItem]) -> str:
        if aq.language == "tr":
            lines = ["Bulunan politika metinlerine göre:"]
        else:
            lines = ["According to the retrieved policy text:"]
        for e in evidence:
            r = e.hit.record
            sentence = _best_sentence(aq, r.text)
            lines.append(f'- "{sentence}" [{e.source_id}: {r.citation_label}]')
        if aq.language == "tr":
            lines.append(
                "\nNot: Çevrimdışı (extractive) modda alıntılar belgenin orijinal dilinde gösterilir."
            )
        return "\n".join(lines)

    def _llm_answer(self, aq: AnalyzedQuery, evidence: list[EvidenceItem], warnings: list[str]):
        assert self.llm is not None
        records = [e.hit.record for e in evidence]
        system = ANSWER_SYSTEM_PROMPT.format(
            language="Turkish" if aq.language == "tr" else "English"
        )
        try:
            data = self.llm.complete_json(system, build_answer_prompt(aq.original, records))
        except Exception as exc:  # provider down or malformed output: fall back, never crash
            logger.warning("LLM answer failed: %s", exc)
            warnings.append(f"LLM unavailable ({exc}); showing extractive evidence instead.")
            return self._extractive_answer(aq, evidence), None, False, None
        by_id = {e.source_id: e.hit.record for e in evidence}
        citations: list[Citation] = []
        for c in data.get("citations") or []:
            sid, quote = str(c.get("source", "")).strip("[] "), str(c.get("quote", "")).strip()
            rec = by_id.get(sid)
            if rec is None or not quote:
                continue
            citations.append(Citation(sid, rec, quote, quote_in_text(quote, rec.text)))
        unverified = [c for c in citations if not c.verified]
        if unverified:
            warnings.append(
                f"{len(unverified)} quotation(s) from the model did not match the source text and are marked unverified."
            )
        if bool(data.get("insufficient_evidence")):
            return (
                str(data.get("answer", "")),
                [c for c in citations if c.verified],
                True,
                data.get("missing_information"),
            )
        if not any(c.verified for c in citations):
            warnings.append(
                "The model's answer could not be verified against the sources; showing extractive evidence instead."
            )
            return self._extractive_answer(aq, evidence), None, False, None
        return str(data.get("answer", "")), citations, False, data.get("missing_information")


def _strip_injection(question: str) -> str:
    """Remove instruction-like sentences so they do not steer retrieval."""
    kept = [s for s in split_sentences(question) if not detect_injection(s)]
    return " ".join(kept) or question


def _best_sentence(aq: AnalyzedQuery, text: str) -> str:
    body = re.sub(r"^\d+(?:\.\d+)+\s+", "", text)
    sentences = split_sentences(body) or [body]
    terms = query_terms(aq)
    return max(sentences, key=lambda s: len(terms & set(tokenize(s))))


def _abstain_text(aq: AnalyzedQuery) -> str:
    if aq.language == "tr":
        return (
            "Belgelerde bu soruyu güvenilir şekilde cevaplayacak yeterli bilgi bulamadım. "
            "Tahmin yürütmek yerine cevap vermiyorum."
        )
    return (
        "I could not find enough information in the documents to answer this reliably, "
        "so I am not going to guess."
    )


def _missing_text(aq: AnalyzedQuery, signals: dict[str, float]) -> str:
    terms = ", ".join(sorted(query_terms(aq))) or "(no content terms)"
    return (
        f"Searched for: {terms}. Best evidence covered {signals['query_term_coverage']:.0%} of these "
        "terms. "
        "The topic may not be covered by the uploaded documents."
    )


def _conflict_text(aq: AnalyzedQuery, conflicts: list[ConflictNote]) -> str:
    parts = []
    for c in conflicts:
        a, b = c.finding.rule_a.record, c.finding.rule_b.record
        parts.append(
            f"{a.citation_label} vs {b.citation_label} ({c.finding.severity.value.replace('_', ' ')})"
        )
    if aq.language == "tr":
        return (
            "Dikkat: Kaynaklar birbiriyle çelişiyor: "
            + "; ".join(parts)
            + ". İnsan incelemesi önerilir."
        )
    return "Attention: the sources disagree: " + "; ".join(parts) + ". Human review is recommended."
