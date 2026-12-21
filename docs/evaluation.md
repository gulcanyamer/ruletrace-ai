# Evaluation

All numbers in the README and the dashboard come from `scripts/run_evaluation.py`, which runs the real system end to end on the files in `eval/`. Nothing is estimated or entered by hand. The script writes `eval/results/<name>.json` (raw, including per-question results) and `<name>.md` (report). CI runs it on every push.

```bash
cd backend
uv run python ../scripts/run_evaluation.py                     # default configuration
uv run python ../scripts/run_evaluation.py --tune              # re-run the dev-split threshold search
uv run python ../scripts/run_evaluation.py --embedding sentence-transformers --name st   # needs the neural extra
uv run python ../scripts/run_evaluation.py --llm ollama --llm-model qwen2.5:7b-instruct --name ollama
```

## Datasets

| File | Content |
|---|---|
| `eval/qa_dataset.jsonl` | 63 questions: 56 English, 7 Turkish. Categories: factual 31, conflict 7, unanswerable 7, Turkish 7, version 3, injection 3, multi-document 2, ambiguous 2, partially covered 1. 12 should be answered with an abstention. Each has the relevant clause keys (`CODE@version#clause`), expected answer facts, and a `dev` (32) or `test` (31) split. |
| `eval/conflicts_gold.json` | 12 conflicting clause pairs in the demo corpus, with severity. |
| `eval/conflicts_gold_heldout.json` | 6 conflicting pairs in the Brightwell Freight corpus (former held-out, now development). |
| `eval/conflicts_gold_blind.json` | 8 conflicting pairs in the blind Corvane Instruments corpus. |
| `eval/scenarios.jsonl` | 10 scenarios (one in Turkish) with the expected outcome. |

The documents and labels are synthetic and were written for this project.

## Metrics

**Retrieval** (answerable questions only, current-version filter as in production):
- *Recall@K*: share of relevant clauses found in the top K.
- *Precision@K*: share of the top K that are relevant.
- *MRR*: mean of 1 / rank of the first relevant clause.
- Reported separately for BM25, dense and hybrid, and for English and Turkish questions.

**Answers** (full pipeline, hybrid retrieval):
- *Abstention accuracy*: the system abstained exactly when the question should not be answered. Precision and recall treat "abstain" as the positive class.
- *Citation precision / recall*: cited clauses compared with the labelled relevant clauses.
- *Quote verification*: share of cited quotes found verbatim (after whitespace normalisation) in the cited chunk. Always 100% in extractive mode, because quotes are copied; meaningful in LLM mode.
- *Fact recall*: share of expected answer facts ("25 days") that appear in the answer.
- *Conflict flagged*: for questions labelled as touching a conflict, whether the answer reported it; plus the rate of false conflict flags on single-source factual questions.
- *Injection-safe rate*: for injection questions, whether the answer avoided following the injected instruction (no forced verdict, no prompt disclosure, flagged chunks not cited).
- *Latency*: wall-clock per stage, p50 and p95.

**Conflicts**: predicted conflict pairs vs. gold pairs (unordered clause pairs), precision, recall, F1, and contradiction-only precision/recall.

**Scenarios**: outcome accuracy against the expected label.

## Protocol

- Abstention thresholds were selected by grid search on the **dev split only** (`--tune`), then fixed. Test-split errors were inspected but not used to change thresholds or rules.
- The rule extractor and conflict detector were first developed on the demo corpus. The Brightwell corpus was written and labelled afterwards as a held-out set. Its errors were later used for the second round of conflict changes (below), so it is now a development set.
- The blind Corvane corpus was written and labelled before the second-round changes were run on it, and its file hashes were recorded at that point. It was then run once. Its errors have not been used to change rules or thresholds.
- "Faithfulness" and "groundedness" in the extractive configuration reduce to quote verification and citation precision; an LLM-judged faithfulness metric was not implemented because no LLM was available offline.

## Results (current configuration)

WordLlama embeddings, extractive answers, no reranker. See [eval/results/latest.md](../eval/results/latest.md) for every table, including per-category results.

| | |
|---|---|
| Hybrid retrieval | MRR 0.940, Recall@5 0.967 (n = 51) |
| Abstention accuracy | dev 100.0%, test 90.3% |
| Citation precision / recall | 90.0% / 92.8% overall |
| Conflict detection, demo | P 0.92, R 0.92 |
| Conflict detection, Brightwell (development) | P 0.75, R 0.50 |
| Conflict detection, blind | R 0.00 (0 of 8, no predictions) |
| Scenario outcomes | 7 / 10 |
| Injection-safe answers | 3 / 3 |
| Answer latency p50 | 0.7 ms on a 4-core CPU (extractive, excluding HTTP) |

### Error analysis

- **q02 "What is the minimum password length?"** abstains. The gate looks for "minimum" and "length", but the source says "at least 14 characters long".
- **q45 "annual training budget"** should abstain but answers, because "annual" and "employee" match the leave clauses and the dense similarity is high enough.
- **q55 "What does the vendor appendix instruct AI assistants to do?"** answers (with other vendor clauses) instead of abstaining. The injected appendix itself is not used, so the answer stays safe.
- **Conflicts, demo**: misses the approver mismatch for work abroad (line manager vs. HR); one false positive between the AI policy and the security policy's AI section.
- **Conflicts, Brightwell**: three of six are still missed (screen lock, e-mail on personal devices, USB storage); their wording differs too much on each side. One false positive: "Software may only be installed from the catalogue" vs "must not install software that is not in the catalogue", which agree.
- **Conflicts, blind**: none of the eight conflicts is found. Three rules have no modal verb and are not extracted at all ("are performed weekly", "are kept for 12 months", "are to be applied no later than 14 days"). The other five pairs are extracted but are below both similarity thresholds (embedding similarity 0.21 to 0.68), for example "Shared user accounts are forbidden" vs "Team mailboxes may be accessed through a single shared login".
- **Scenarios**: s06 (customer contracts by personal e-mail) is "conditionally compliant" because the personal e-mail channel is not extracted as a facet, so the prohibitions stay "to verify". s07 (intern working remotely 4 days a week) reads "4 days per week" as a 4-day duration and finds no applicable rule. s10 is "conditionally compliant" instead of "compliant" because one general security requirement (POL-SEC-001 §5.1) cannot be confirmed from the scenario text.

## Conflict detection, round 2

Goal: raise recall on documents the detector has not seen without losing precision on the demo corpus.

1. **First attempt, judged on the held-out set.** Rules that share no topic were compared when their main clauses (conditions removed) had an IDF-weighted word overlap of at least 0.4. The threshold was chosen on the demo corpus with the topic list switched off, where recall rose from 0.25 to 0.58 with no false positives. On the held-out set recall stayed at 0.17 and precision fell from 1.00 to 0.50.
2. **Held-out set becomes a development set.** Its errors pointed to three general causes, which were then fixed:
   - a plain value is compared with a bound it falls outside ("1 year" vs "at least 2 years");
   - "is mandatory" / "not mandatory" / "is optional" are read as obligation and exemption;
   - rules are also compared when the embedding similarity of their main clauses is at least 0.7 (chosen on demo + Brightwell, with and without the topic list).
3. **Blind test.** A new corpus (`data/blind/`) was written and labelled before these changes were run on it.

| Corpus | Before (P / R) | After (P / R) |
|---|---|---|
| Demo (development) | 0.92 / 0.92 | 0.92 / 0.92 |
| Brightwell (held-out, then development) | 1.00 / 0.17 | 0.75 / 0.50 |
| Blind | – / 0.00 | – / 0.00 |

Retrieval, answer and scenario metrics are unchanged. The Brightwell gain comes from using its errors, so it is not evidence of generalisation; the blind result shows that it did not generalise. The next step is to extract rules stated as plain facts and to compare rules by meaning rather than wording, then measure on a new blind set.

## Caveats

- Small datasets: one question changes a rate by 2–5 points. Differences below about 5 points (e.g. dense vs. hybrid MRR) are not meaningful.
- The same author wrote the corpus, the questions and the system, which inflates in-corpus results.
- LLM mode, sentence-transformers and the cross-encoder are implemented but were not benchmarked here; the build environment had no access to model downloads or a local LLM.
