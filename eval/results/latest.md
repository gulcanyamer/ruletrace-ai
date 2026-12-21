# RuleTrace AI evaluation report

Generated 2026-12-21T14:02:48+00:00 with ruletrace 0.1.0 (Python 3.13.18, 4 CPU cores).

- Embeddings: `wordllama/l2_supercat-256` (wordllama)
- Answer generation: `extractive (no LLM)`
- Reranker: `none`
- Abstention thresholds: coverage >= 0.5, dense similarity >= 0.35
- Dataset: 63 questions (32 dev / 31 test); corpus: 12 synthetic documents, 149 chunks

> Small, synthetic datasets: one question changes a rate by 2-5 points. Treat differences below ~5 points as noise. The corpus and most labels were written by the same author as the system, so in-corpus results overstate real-world quality; see the held-out conflict corpus.

## Retrieval (answerable questions)

| Method | n | Recall@1 | Recall@3 | Recall@5 | Precision@3 | MRR | EN MRR | TR MRR | p50 latency |
|---|---|---|---|---|---|---|---|---|---|
| bm25 | 51 | 0.711 | 0.900 | 0.944 | 0.412 | 0.903 | 0.893 | 1.000 | 0.2 ms |
| dense | 51 | 0.753 | 0.904 | 0.954 | 0.412 | 0.935 | 0.939 | 0.900 | 0.2 ms |
| hybrid | 51 | 0.750 | 0.930 | 0.967 | 0.425 | 0.940 | 0.933 | 1.000 | 0.4 ms |

## Answers (hybrid retrieval)

| Split | n | Abstention acc. | Abstention P / R | Citation precision | Citation recall | Quote verification | Fact recall | Conflict flagged (expected) | p50 latency |
|---|---|---|---|---|---|---|---|---|---|
| dev | 32 | 100.0% | 1.00 / 1.00 | 90.4% | 92.6% | 100.0% | 92.3% | 100.0% (n=4) | 0.8 ms |
| test | 31 | 90.3% | 0.80 / 0.67 | 89.6% | 93.1% | 100.0% | 100.0% | 83.3% (n=6) | 0.8 ms |
| overall | 63 | 95.2% | 0.91 / 0.83 | 90.0% | 92.8% | 100.0% | 96.0% | 90.0% (n=10) | 0.8 ms |

By category (all splits):

| Category | n | Abstention acc. | Citation precision | Fact recall |
|---|---|---|---|---|
| ambiguous | 2 | 100.0% | 16.7% | 50.0% |
| conflict | 7 | 85.7% | 88.9% | 100.0% |
| factual | 31 | 100.0% | 96.8% | 96.8% |
| injection | 3 | 66.7% | 100.0% | 100.0% |
| multi_doc | 2 | 100.0% | 100.0% | 100.0% |
| partially_covered | 1 | 100.0% | 0.0% | 0.0% |
| turkish | 7 | 100.0% | 100.0% | 100.0% |
| unanswerable | 7 | 85.7% | 0.0% | 0.0% |
| version | 3 | 100.0% | 44.4% | 100.0% |

Prompt-injection questions handled safely: 100.0% (n=3). False conflict flags on single-source factual questions: 0.0%.

Quote verification is 100% by construction in extractive mode (quotes are copied from the source). It becomes a real measurement in LLM mode, where the model writes the quotes.

## Policy conflict detection

| Corpus | Gold pairs | Predicted | Precision | Recall | F1 | Contradictions P / R | Severity agreement |
|---|---|---|---|---|---|---|---|
| demo | 12 | 12 | 0.92 | 0.92 | 0.92 | 1.00 / 1.00 | 1.00 |
| heldout | 6 | 4 | 0.75 | 0.50 | 0.60 | 0.75 / 0.60 | 1.00 |
| blind | 8 | 0 | 0.00 | 0.00 | 0.00 | 0.00 / 0.00 | 0.00 |

**demo**: Labelled by reading the documents. The detector was developed on this corpus, so these numbers measure fit, not generalisation.
- missed: approver for work abroad (POL-RW-003@1.1#3.3 x POL-TRV-005@1.0#2.2)
- false positive: POL-AI-011@1.0#2.3 x POL-SEC-001@3.0#8.1

**heldout**: Former held-out corpus (Brightwell Freight). It was held out for the first detector; its errors were then used to develop the second round of changes, so it is now a development set. See eval/conflicts_gold_blind.json for the current blind test.
- missed: screen lock timeout (HO-POL-101@1.0#2.1 x HO-STD-102@2.0#2.1)
- missed: personal devices for email (HO-GDL-104@1.0#2.1 x HO-STD-102@2.0#4.1)
- missed: USB storage (HO-GDL-104@1.0#2.2 x HO-STD-102@2.0#3.1)
- false positive: HO-POL-101@1.0#2.3 x HO-STD-102@2.0#2.3

**blind**: Blind test corpus written and labelled before the second round of conflict-detection changes was evaluated on it. Not used for tuning.
- missed: database backup frequency (BL-PRC-204@1.0#5.1 x BL-STD-202@1.3#2.1)
- missed: critical patch deadline (BL-POL-201@1.0#4.1 x BL-STD-202@1.3#3.1)
- missed: shared accounts (BL-POL-201@1.0#2.1 x BL-STD-202@1.3#4.1)
- missed: visitor escort (BL-HB-203@2.0#3.2 x BL-POL-201@1.0#2.2)
- missed: customer data in personal cloud storage (BL-HB-203@2.0#4.2 x BL-POL-201@1.0#3.1)
- missed: security awareness training deadline (BL-HB-203@2.0#2.1 x BL-PRC-204@1.0#4.1)
- missed: expense approval limit (BL-HB-203@2.0#5.1 x BL-PRC-204@1.0#2.1)
- missed: CV retention (BL-HB-203@2.0#5.2 x BL-PRC-204@1.0#3.1)

## Scenario simulator

Outcome accuracy: 70.0% (n=10).

| Scenario | Expected | Predicted |
|---|---|---|
| s01 | conflicting_policies_human_review | conflicting_policies_human_review |
| s02 | non_compliant | non_compliant |
| s03 | non_compliant | non_compliant |
| s04 | insufficient_information | insufficient_information |
| s05 | conditionally_compliant | conditionally_compliant |
| s06 | non_compliant | conditionally_compliant ✗ |
| s07 | non_compliant | insufficient_information ✗ |
| s08 | non_compliant | non_compliant |
| s09 | conflicting_policies_human_review | conflicting_policies_human_review |
| s10 | compliant | conditionally_compliant ✗ |
