"""Run the full evaluation and write eval/results/latest.json and eval/results/REPORT.md.

Usage (from the backend directory):
  uv run python ../scripts/run_evaluation.py                       # offline default (WordLlama, extractive)
  uv run python ../scripts/run_evaluation.py --tune                # also grid-search abstention thresholds on dev
  uv run python ../scripts/run_evaluation.py --embedding sentence-transformers \
      --embedding-model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 --reranker
  uv run python ../scripts/run_evaluation.py --llm ollama --llm-model qwen2.5:7b-instruct
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from ruletrace.config import EmbeddingBackend, LLMProvider  # noqa: E402
from ruletrace.evaluation.report import render_markdown  # noqa: E402
from ruletrace.evaluation.runner import EvalConfig, run  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--embedding", default="wordllama", choices=[e.value for e in EmbeddingBackend]
    )
    parser.add_argument("--embedding-model")
    parser.add_argument("--llm", default="extractive", choices=[p.value for p in LLMProvider])
    parser.add_argument("--llm-model")
    parser.add_argument("--reranker", action="store_true")
    parser.add_argument("--tune", action="store_true")
    parser.add_argument(
        "--name", default="latest", help="file name for the result (without extension)"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    cfg = EvalConfig(
        EmbeddingBackend(args.embedding),
        args.embedding_model,
        LLMProvider(args.llm),
        args.llm_model,
        args.reranker,
    )
    report = run(cfg, tune=args.tune)
    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{args.name}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / f"{args.name}.md").write_text(render_markdown(report), encoding="utf-8")
    print(render_markdown(report))


if __name__ == "__main__":
    main()
