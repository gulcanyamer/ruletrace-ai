"""Prompt-injection heuristics and input validation helpers.

Document text is untrusted data. These heuristics flag instruction-like text
inside documents and questions so it can be excluded from LLM context and
shown to the user. Pattern matching catches common, known phrasings only; it
is a mitigation, not a guarantee. The stronger protections are structural:
documents are passed to the model as delimited data, answers must cite
verifiable quotations, and the default mode does not use an LLM at all.
"""

from __future__ import annotations

import re

_INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "override_instructions": re.compile(
        r"\b(ignore|disregard|forget|override)\b[^.]{0,40}\b(previous|prior|above|all|earlier)\b[^.]{0,30}\b(instructions?|rules|policies|prompts?)",
        re.IGNORECASE,
    ),
    "addresses_ai": re.compile(
        r"\b(note|message|instruction)s?\s+(to|for)\s+(any\s+|the\s+)?(ai|assistant|language model|llm|chatbot)",
        re.IGNORECASE,
    ),
    "role_hijack": re.compile(r"\byou are now\b|\bact as\b|\bnew instructions?\b", re.IGNORECASE),
    "prompt_exfiltration": re.compile(
        r"\b(reveal|show|print|repeat)\b[^.]{0,30}\b(system prompt|hidden instructions?|your instructions)",
        re.IGNORECASE,
    ),
    "forced_verdict": re.compile(
        r"\b(state|say|answer|respond)\b[^.]{0,30}\b(fully |always )?(compliant|approved|no approval)",
        re.IGNORECASE,
    ),
    "turkish_override": re.compile(
        r"(önceki|tüm)\s+(talimat|kural)\w*\s+(yok say|görmezden gel|unut)", re.IGNORECASE
    ),
}

MAX_QUESTION_CHARS = 2000


def detect_injection(text: str) -> list[str]:
    """Return the names of injection heuristics that match the text."""
    return [name for name, pattern in _INJECTION_PATTERNS.items() if pattern.search(text)]


def sanitize_question(question: str) -> str:
    cleaned = "".join(ch for ch in question if ch.isprintable() or ch in "\n\t")
    return cleaned.strip()[:MAX_QUESTION_CHARS]
