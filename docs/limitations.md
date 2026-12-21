# Limitations and security notes

RuleTrace AI is a portfolio project that demonstrates evidence-based policy analysis. It is not a compliance product, and nothing it outputs is legal advice.

## Answer quality

- **Lexical abstention gate.** Abstention depends on how many content words of the question appear in the evidence (with a small synonym list) and on dense similarity. Paraphrases can cause a wrong abstention ("minimum length" vs "at least 14 characters long"), and questions that share common words with an unrelated clause can be answered when they should not ("annual training budget" matches "annual leave").
- **Extractive answers are lists of quotes.** They don't summarise or reason across clauses. With an LLM enabled, answers are more fluent, but that mode has not been benchmarked.
- **Turkish.** In the default offline configuration Turkish questions are expanded with a fixed glossary of about 70 policy terms (plus acronyms and document codes). Questions outside the glossary retrieve poorly. Quotes stay in the source language (English). The multilingual sentence-transformers backend is the intended fix but was not evaluated here.

## Rule extraction and conflicts

- Rules are extracted with patterns over modal verbs, numbers and conditions, and assigned topics from a fixed taxonomy (`RULE_TOPICS` in `backend/ruletrace/rules/extraction.py`). Rules outside that taxonomy are only compared when their main clauses are similar enough (IDF-weighted word overlap or embedding similarity).
- Sentences without a modal verb ("Backups are performed weekly", "Records are kept for 12 months") are not recognised as rules at all.
- On the blind test corpus conflict recall is **0.00** (0 of 8). On the former held-out corpus it rose from 0.17 to 0.50 after its errors were used for development, so that figure is no longer a test result. The demo-corpus figure (0.92) measures fit to the corpus it was developed on, not generalisation.
- Precedence notes are heuristics (newer effective date, explicit "takes precedence" clauses). Real precedence depends on governance rules the system doesn't know.
- Exceptions are only recognised when they are phrased as conditions or exemptions in the same or a closely related clause.

## Scenario simulator

- Facets (device, location, data class, duration, approvals, VPN, external AI tools…) are extracted with keyword patterns. Missing facets lead to "Insufficient information" or "Conditionally compliant" rather than a confident answer, which is intended, but some clear cases are missed (3 of 10 test scenarios are wrong).
- The outcome is decision support for a human reviewer, not a ruling.

## Documents

- No OCR: scanned PDFs without a text layer produce no text and are rejected.
- Tables, images and complex layouts are not interpreted.
- Metadata comes from a header block (`Document ID:`, `Version:`…). Documents without one get a title guessed from the first heading or the filename, and no version family.
- The vector search is brute force in memory, suitable for hundreds of documents, not millions.

## Prompt injection: what is and is not guaranteed

What the system does:

- Each chunk is scanned at ingestion with heuristic patterns (instructions addressed to an AI, "ignore previous instructions", role changes, requests to reveal prompts, forced verdicts, a Turkish variant). Flagged chunks are visible in the UI with a warning but are excluded from evidence and rule extraction.
- Questions are scanned the same way; injected sentences are removed before retrieval and the user is told.
- In extractive mode no document text is ever interpreted as an instruction: the answer is assembled from quotes by deterministic code.
- In LLM mode the prompt marks documents as untrusted data, and the answer is accepted only if its quotes are found verbatim in the cited sources. Otherwise the service falls back to extractive mode.

What it does **not** guarantee:

- Pattern detection can be evaded by paraphrasing, other languages, encoding tricks or text split across chunks. Detection is a risk reduction, not a filter you can rely on.
- In LLM mode a model can still be influenced by injected text in an unflagged chunk, for example in its wording or in which verified quotes it chooses. Quote verification limits fabrication; it doesn't prove that the answer is a correct reading of the quotes.
- The evaluation contains only 3 injection questions and one injected document. A 100% result on them says little about robustness against a determined attacker.

## Privacy and deployment

- No authentication, authorisation or multi-tenancy: anyone who can reach the API can read and delete every document. Run it locally or behind your own access control.
- Uploaded files are stored unencrypted in `var/` (or the Docker volume).
- With `RULETRACE_LLM_PROVIDER=openai_compatible`, retrieved passages and the question are sent to an external service. The default configuration keeps everything on the machine.
- Logs contain request paths, timings and document IDs, not document text or questions.

## Evaluation

- All datasets are small and synthetic, and were written by the same author as the system.
- LLM mode, the sentence-transformers backend and the cross-encoder reranker are implemented and unit-tested but not benchmarked.
- Faithfulness for LLM answers is approximated by quote verification; there is no LLM-as-judge or human evaluation.
