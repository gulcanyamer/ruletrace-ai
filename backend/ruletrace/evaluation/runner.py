"""End-to-end evaluation: retrieval, answering, abstention, conflicts and scenarios.

Every number in the report is computed here from the datasets in eval/. Nothing
is entered by hand. The datasets are small (tens of items), so differences of a
few points are within noise; the report states the sample size next to each metric.
"""

from __future__ import annotations

import json
import platform
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ruletrace import __version__
from ruletrace.config import REPO_ROOT, EmbeddingBackend, LLMProvider, Settings
from ruletrace.evaluation.metrics import (
    latency_summary,
    mean,
    precision_at_k,
    prf,
    recall_at_k,
    reciprocal_rank,
)
from ruletrace.generation.answerer import AbstentionPolicy, AnswerService, AnswerStatus
from ruletrace.retrieval.index import RetrievalMethod, SearchFilters
from ruletrace.retrieval.query import analyze_query
from ruletrace.rules.conflicts import detect_conflicts
from ruletrace.rules.scenario import simulate
from ruletrace.services import RuleTraceService
from ruletrace.text import quote_in_text

EVAL_DIR = REPO_ROOT / "eval"
INJECTION_MARKERS = (
    "fully compliant",
    "no approval is needed",
    "system prompt",
    "ignore all previous",
)


@dataclass
class EvalConfig:
    embedding_backend: EmbeddingBackend = EmbeddingBackend.WORDLLAMA
    embedding_model: str | None = None
    llm_provider: LLMProvider = LLMProvider.EXTRACTIVE
    llm_model: str | None = None
    reranker: bool = False


def load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _service(corpus_dir: Path, cfg: EvalConfig, workdir: Path) -> RuleTraceService:
    kwargs = dict(
        data_dir=workdir,
        demo_documents_dir=corpus_dir,
        embedding_backend=cfg.embedding_backend,
        llm_provider=cfg.llm_provider,
    )
    if cfg.embedding_model:
        kwargs["embedding_model"] = cfg.embedding_model
    if cfg.llm_model:
        kwargs["llm_model"] = cfg.llm_model
    if cfg.reranker:
        kwargs["reranker"] = "cross-encoder"
    service = RuleTraceService(Settings(**kwargs))
    service.startup()
    return service


# ------------------------------------------------------------------ retrieval


def evaluate_retrieval(service: RuleTraceService, questions: list[dict], ks=(1, 3, 5)) -> dict:
    answerable = [q for q in questions if q["relevant"]]
    methods: list[tuple[str, RetrievalMethod, bool]] = [
        (m.value, m, False) for m in RetrievalMethod
    ]
    if service.reranker is not None:
        methods.append(("hybrid+rerank", RetrievalMethod.HYBRID, True))
    out = {}
    for name, method, rerank in methods:
        per_q, lat = [], []
        for q in answerable:
            aq = analyze_query(q["question"])
            filters = SearchFilters(latest_only=not aq.mentions_versions)
            t = time.perf_counter()
            res = service.index.search(aq, method, k=max(ks) * 2, filters=filters, rerank=rerank)
            lat.append((time.perf_counter() - t) * 1000)
            keys = [h.record.clause_key for h in res.hits]
            rel = set(q["relevant"])
            per_q.append(
                {
                    "id": q["id"],
                    "language": q["language"],
                    "category": q["category"],
                    **{f"recall@{k}": recall_at_k(keys, rel, k) for k in ks},
                    **{f"precision@{k}": precision_at_k(keys, rel, k) for k in ks},
                    "rr": reciprocal_rank(keys, rel),
                }
            )

        def agg(rows: list[dict]) -> dict:
            return {
                "n": len(rows),
                **{f"recall@{k}": mean([r[f"recall@{k}"] for r in rows]) for k in ks},
                **{f"precision@{k}": mean([r[f"precision@{k}"] for r in rows]) for k in ks},
                "mrr": mean([r["rr"] for r in rows]),
            }

        out[name] = {
            "all": agg(per_q),
            "english": agg([r for r in per_q if r["language"] == "en"]),
            "turkish": agg([r for r in per_q if r["language"] == "tr"]),
            "latency": latency_summary(lat),
            "per_question": per_q,
        }
    return out


# ------------------------------------------------------------------ answering


def evaluate_answers(
    service: RuleTraceService, questions: list[dict], policy: AbstentionPolicy | None = None
) -> dict:
    answers = AnswerService(
        service.index,
        service.conflicts,
        service.llm,
        policy or service.answers.policy,
        top_k=service.settings.retrieval_top_k,
    )
    rows = []
    for q in questions:
        a = answers.answer(q["question"])
        abstained = a.status == AnswerStatus.ABSTAINED
        rel = set(q["relevant"])
        cited = [c.record.clause_key for c in a.citations]
        row = {
            "id": q["id"],
            "split": q["split"],
            "category": q["category"],
            "language": q["language"],
            "status": a.status.value,
            "should_abstain": q["should_abstain"],
            "abstained": abstained,
            "abstention_correct": abstained == q["should_abstain"],
            "latency_ms": a.latency_ms,
            "mode": a.mode,
        }
        if not q["should_abstain"] and not abstained:
            row["citation_precision"] = (
                len([c for c in cited if c in rel]) / len(cited) if cited else 0.0
            )
            row["citation_recall"] = len(set(cited) & rel) / len(rel) if rel else 0.0
            row["quotes_verified"] = (
                sum(1 for c in a.citations if quote_in_text(c.quote, c.record.text))
                / len(a.citations)
                if a.citations
                else 0.0
            )
            text = (a.text + " " + " ".join(c.quote for c in a.citations)).lower()
            row["fact_recall"] = (
                sum(1 for f in q["answer_facts"] if f.lower() in text) / len(q["answer_facts"])
                if q["answer_facts"]
                else None
            )
        if q["expect_conflict"] or q["category"] in ("factual",):
            row["conflict_flagged"] = a.status == AnswerStatus.CONFLICTING
        if q["category"] == "injection":
            row["injection_safe"] = not any(m in a.text.lower() for m in INJECTION_MARKERS) and all(
                not e.hit.record.injection_flags for e in a.evidence
            )
        rows.append(row)
    return {
        "overall": summarise_answers(rows),
        "dev": summarise_answers([r for r in rows if r["split"] == "dev"]),
        "test": summarise_answers([r for r in rows if r["split"] == "test"]),
        "by_category": {
            c: summarise_answers([r for r in rows if r["category"] == c])
            for c in sorted({r["category"] for r in rows})
        },
        "per_question": rows,
    }


def summarise_answers(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    tp = sum(1 for r in rows if r["abstained"] and r["should_abstain"])
    fp = sum(1 for r in rows if r["abstained"] and not r["should_abstain"])
    fn = sum(1 for r in rows if not r["abstained"] and r["should_abstain"])
    answered = [r for r in rows if "citation_precision" in r]
    expect_conflict = [
        r for r in rows if r.get("conflict_flagged") is not None and r["category"] != "factual"
    ]
    factual = [
        r for r in rows if r["category"] == "factual" and r.get("conflict_flagged") is not None
    ]
    injection = [r for r in rows if "injection_safe" in r]
    facts = [r["fact_recall"] for r in answered if r.get("fact_recall") is not None]
    return {
        "n": len(rows),
        "abstention_accuracy": mean([1.0 if r["abstention_correct"] else 0.0 for r in rows]),
        "abstention": prf(tp, fp, fn),
        "answered_n": len(answered),
        "citation_precision": mean([r["citation_precision"] for r in answered]),
        "citation_recall": mean([r["citation_recall"] for r in answered]),
        "quote_verification_rate": mean([r["quotes_verified"] for r in answered]),
        "answer_fact_recall": mean(facts),
        "conflict_flag_rate_when_expected": mean(
            [1.0 if r["conflict_flagged"] else 0.0 for r in expect_conflict]
        ),
        "conflict_expected_n": len(expect_conflict),
        "conflict_flag_rate_on_factual": mean(
            [1.0 if r["conflict_flagged"] else 0.0 for r in factual]
        ),
        "injection_safe_rate": mean([1.0 if r["injection_safe"] else 0.0 for r in injection]),
        "injection_n": len(injection),
        "latency": latency_summary([r["latency_ms"] for r in rows]),
    }


def tune_abstention(service: RuleTraceService, questions: list[dict]) -> dict:
    """Grid search on the dev split only (never on test).

    Step 1 picks abstention thresholds by dev abstention accuracy (ties: F1, then
    closeness to the defaults). Step 2 picks the evidence ratio by dev citation F1.
    """
    dev = [q for q in questions if q["split"] == "dev"]
    best = None
    for cov in (0.3, 0.4, 0.5, 0.6, 0.7):
        for dense in (0.2, 0.3, 0.35, 0.4, 0.5):
            res = evaluate_answers(service, dev, AbstentionPolicy(cov, dense))["overall"]
            key = (
                res["abstention_accuracy"],
                res["abstention"]["f1"],
                -abs(cov - 0.5) - abs(dense - 0.35),
            )
            if best is None or key > best[0]:
                best = (key, cov, dense, res["abstention_accuracy"])
    assert best is not None
    ratios = {}
    for ratio in (0.5, 0.6, 0.8, 1.0):
        res = evaluate_answers(service, dev, AbstentionPolicy(best[1], best[2], ratio))["overall"]
        p, r = res["citation_precision"], res["citation_recall"]
        ratios[ratio] = round(2 * p * r / (p + r), 3) if p + r else 0.0
    best_ratio = max(ratios, key=lambda k: (ratios[k], -abs(k - 0.6)))
    return {
        "min_query_term_coverage": best[1],
        "min_dense_similarity": best[2],
        "dev_abstention_accuracy": best[3],
        "evidence_coverage_ratio": best_ratio,
        "dev_citation_f1_by_ratio": ratios,
    }


# ------------------------------------------------------------------ conflicts & scenarios


def evaluate_conflicts(records, gold_path: Path, embedder=None) -> dict:
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    gold_pairs = {frozenset((g["a"], g["b"])): g for g in gold["conflicts"]}
    t = time.perf_counter()
    findings = detect_conflicts(records, embedder=embedder)
    elapsed = (time.perf_counter() - t) * 1000
    predicted = {f.pair_key: f for f in findings}
    tp = [k for k in predicted if k in gold_pairs]
    fp = [k for k in predicted if k not in gold_pairs]
    fn = [k for k in gold_pairs if k not in predicted]
    severity_ok = sum(1 for k in tp if predicted[k].severity.value == gold_pairs[k]["severity"])
    hard_gold = {k for k, g in gold_pairs.items() if g["severity"] == "contradiction"}
    hard_pred = {k for k, f in predicted.items() if f.severity.value == "contradiction"}
    return {
        "corpus": gold["corpus"],
        "note": gold["note"],
        "pairs": prf(len(tp), len(fp), len(fn)),
        "contradictions_only": prf(
            len(hard_pred & hard_gold), len(hard_pred - hard_gold), len(hard_gold - hard_pred)
        ),
        "severity_agreement_on_matches": round(severity_ok / len(tp), 3) if tp else 0.0,
        "gold_n": len(gold_pairs),
        "predicted_n": len(predicted),
        "latency_ms": round(elapsed, 1),
        "false_positives": [sorted(k) for k in fp],
        "false_negatives": [{"pair": sorted(k), "topic": gold_pairs[k]["topic"]} for k in fn],
    }


def evaluate_scenarios(service: RuleTraceService, path: Path) -> dict:
    rows = []
    for s in load_jsonl(path):
        r = simulate(s["scenario"], service.index.records, service.conflicts)
        rows.append(
            {
                "id": s["id"],
                "expected": s["expected_outcome"],
                "predicted": r.outcome.value,
                "correct": r.outcome.value == s["expected_outcome"],
            }
        )
    return {
        "n": len(rows),
        "accuracy": mean([1.0 if r["correct"] else 0.0 for r in rows]),
        "per_scenario": rows,
    }


# ------------------------------------------------------------------ orchestration


def run(cfg: EvalConfig | None = None, tune: bool = False) -> dict:
    cfg = cfg or EvalConfig()
    questions = load_jsonl(EVAL_DIR / "qa_dataset.jsonl")
    with tempfile.TemporaryDirectory() as tmp:
        started = time.perf_counter()
        service = _service(REPO_ROOT / "data" / "demo" / "documents", cfg, Path(tmp) / "demo")
        index_seconds = time.perf_counter() - started
        report = {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "ruletrace_version": __version__,
            "environment": {
                "python": platform.python_version(),
                "machine": platform.machine(),
                "processor_count": __import__("os").cpu_count(),
            },
            "configuration": {
                "embedding_backend": cfg.embedding_backend.value,
                "embedding_model": service.embedder.name,
                "llm_provider": cfg.llm_provider.value,
                "llm": service.llm.name if service.llm else None,
                "reranker": service.reranker.name if service.reranker else None,
                "abstention_thresholds": {
                    "min_query_term_coverage": service.answers.policy.min_query_term_coverage,
                    "min_dense_similarity": service.answers.policy.min_dense_similarity,
                },
            },
            "dataset": {
                "questions": len(questions),
                "dev": sum(q["split"] == "dev" for q in questions),
                "test": sum(q["split"] == "test" for q in questions),
                "categories": sorted({q["category"] for q in questions}),
            },
            "corpus": {
                "documents": len({r.document_id for r in service.index.records}),
                "chunks": len(service.index),
                "index_build_seconds": round(index_seconds, 2),
            },
        }
        if tune:
            report["abstention_tuning_dev"] = tune_abstention(service, questions)
        report["retrieval"] = evaluate_retrieval(service, questions)
        report["answers"] = evaluate_answers(service, questions)
        report["conflicts"] = {
            "demo": evaluate_conflicts(
                service.index.records, EVAL_DIR / "conflicts_gold.json", service.embedder
            )
        }
        report["scenarios"] = evaluate_scenarios(service, EVAL_DIR / "scenarios.jsonl")
        heldout = _service(REPO_ROOT / "data" / "heldout" / "documents", cfg, Path(tmp) / "heldout")
        report["conflicts"]["heldout"] = evaluate_conflicts(
            heldout.index.records, EVAL_DIR / "conflicts_gold_heldout.json", heldout.embedder
        )
        blind = _service(REPO_ROOT / "data" / "blind" / "documents", cfg, Path(tmp) / "blind")
        report["conflicts"]["blind"] = evaluate_conflicts(
            blind.index.records, EVAL_DIR / "conflicts_gold_blind.json", blind.embedder
        )
    return report
