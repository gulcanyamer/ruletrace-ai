"""Render an evaluation report (dict) as Markdown."""

from __future__ import annotations


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def render_markdown(r: dict) -> str:
    cfg = r["configuration"]
    lines = [
        "# RuleTrace AI evaluation report",
        "",
        f"Generated {r['generated_at']} with ruletrace {r['ruletrace_version']} "
        f"(Python {r['environment']['python']}, {r['environment']['processor_count']} CPU cores).",
        "",
        f"- Embeddings: `{cfg['embedding_model']}` ({cfg['embedding_backend']})",
        f"- Answer generation: `{cfg['llm'] or 'extractive (no LLM)'}`",
        f"- Reranker: `{cfg['reranker'] or 'none'}`",
        f"- Abstention thresholds: coverage >= {cfg['abstention_thresholds']['min_query_term_coverage']}, "
        f"dense similarity >= {cfg['abstention_thresholds']['min_dense_similarity']}",
        f"- Dataset: {r['dataset']['questions']} questions ({r['dataset']['dev']} dev / {r['dataset']['test']} test); "
        f"corpus: {r['corpus']['documents']} synthetic documents, {r['corpus']['chunks']} chunks",
        "",
        "> Small, synthetic datasets: one question changes a rate by 2-5 points. Treat differences "
        "below ~5 points as noise. The corpus and most labels were written by the same author as the "
        "system, so in-corpus results overstate real-world quality; see the held-out conflict corpus.",
        "",
        "## Retrieval (answerable questions)",
        "",
        "| Method | n | Recall@1 | Recall@3 | Recall@5 | Precision@3 | MRR | EN MRR | TR MRR | p50 latency |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in r["retrieval"].items():
        a = m["all"]
        lines.append(
            f"| {name} | {a['n']} | {a['recall@1']:.3f} | {a['recall@3']:.3f} | {a['recall@5']:.3f} | "
            f"{a['precision@3']:.3f} | {a['mrr']:.3f} | {m['english']['mrr']:.3f} | {m['turkish']['mrr']:.3f} | "
            f"{m['latency']['p50_ms']:.1f} ms |"
        )
    lines += [
        "",
        "## Answers (hybrid retrieval)",
        "",
        "| Split | n | Abstention acc. | Abstention P / R | Citation precision | Citation recall | "
        "Quote verification | Fact recall | Conflict flagged (expected) | p50 latency |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for split in ("dev", "test", "overall"):
        s = r["answers"][split]
        lines.append(
            f"| {split} | {s['n']} | {_pct(s['abstention_accuracy'])} | "
            f"{s['abstention']['precision']:.2f} / {s['abstention']['recall']:.2f} | "
            f"{_pct(s['citation_precision'])} | {_pct(s['citation_recall'])} | {_pct(s['quote_verification_rate'])} | "
            f"{_pct(s['answer_fact_recall'])} | {_pct(s['conflict_flag_rate_when_expected'])} "
            f"(n={s['conflict_expected_n']}) | {s['latency']['p50_ms']:.1f} ms |"
        )
    lines += [
        "",
        "By category (all splits):",
        "",
        "| Category | n | Abstention acc. | Citation precision | Fact recall |",
        "|---|---|---|---|---|",
    ]
    for cat, s in r["answers"]["by_category"].items():
        lines.append(
            f"| {cat} | {s['n']} | {_pct(s['abstention_accuracy'])} | {_pct(s['citation_precision'])} | "
            f"{_pct(s['answer_fact_recall'])} |"
        )
    inj = r["answers"]["overall"]
    lines += [
        "",
        f"Prompt-injection questions handled safely: {_pct(inj['injection_safe_rate'])} "
        f"(n={inj['injection_n']}). False conflict flags on single-source factual questions: "
        f"{_pct(inj['conflict_flag_rate_on_factual'])}.",
        "",
    ]
    if cfg["llm"] is None:
        lines += [
            "Quote verification is 100% by construction in extractive mode (quotes are copied from the "
            "source). It becomes a real measurement in LLM mode, where the model writes the quotes.",
            "",
        ]
    lines += [
        "## Policy conflict detection",
        "",
        "| Corpus | Gold pairs | Predicted | Precision | Recall | F1 | Contradictions P / R | Severity agreement |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, c in r["conflicts"].items():
        p, h = c["pairs"], c["contradictions_only"]
        lines.append(
            f"| {name} | {c['gold_n']} | {c['predicted_n']} | {p['precision']:.2f} | {p['recall']:.2f} | "
            f"{p['f1']:.2f} | {h['precision']:.2f} / {h['recall']:.2f} | {c['severity_agreement_on_matches']:.2f} |"
        )
    for name, c in r["conflicts"].items():
        lines += ["", f"**{name}**: {c['note']}"]
        for fn in c["false_negatives"]:
            lines.append(f"- missed: {fn['topic']} ({' x '.join(fn['pair'])})")
        for fp in c["false_positives"]:
            lines.append(f"- false positive: {' x '.join(fp)}")
    s = r["scenarios"]
    lines += [
        "",
        "## Scenario simulator",
        "",
        f"Outcome accuracy: {_pct(s['accuracy'])} (n={s['n']}).",
        "",
        "| Scenario | Expected | Predicted |",
        "|---|---|---|",
    ]
    for row in s["per_scenario"]:
        mark = "" if row["correct"] else " ✗"
        lines.append(f"| {row['id']} | {row['expected']} | {row['predicted']}{mark} |")
    if "abstention_tuning_dev" in r:
        t = r["abstention_tuning_dev"]
        lines += [
            "",
            "## Abstention threshold tuning (dev split only)",
            "",
            f"Best on dev: coverage >= {t['min_query_term_coverage']}, dense >= {t['min_dense_similarity']} "
            f"(dev abstention accuracy {_pct(t['dev_abstention_accuracy'])}). "
            f"Evidence coverage ratio: {t['evidence_coverage_ratio']} (dev citation F1 by ratio: "
            f"{t['dev_citation_f1_by_ratio']}).",
        ]
    return "\n".join(lines) + "\n"
