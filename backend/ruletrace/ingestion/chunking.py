"""Structure-aware chunking.

Policies are written as numbered clauses, and a clause is the unit people cite
("POL-SEC-001 section 4.2"). Chunking on clause boundaries therefore gives
precise citations. Unnumbered text falls back to word-window chunking with
overlap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ruletrace.ingestion.parsers import Block

_CLAUSE_RE = re.compile(r"^(?P<id>\d+(?:\.\d+)+)\s+(?P<body>.+)$", re.DOTALL)
_HEADING_RE = re.compile(r"^(?P<num>\d+)\.\s+(?P<title>.+)$")

MAX_WORDS = 160
OVERLAP_WORDS = 30


@dataclass(slots=True)
class Chunk:
    ordinal: int
    text: str
    section_number: str | None
    section_title: str | None
    clause_id: str | None
    page_start: int
    page_end: int


def chunk_blocks(blocks: list[Block], skip: int = 0) -> list[Chunk]:
    chunks: list[Chunk] = []
    section_number: str | None = None
    section_title: str | None = None
    buffer: list[Block] = []

    def flush() -> None:
        if buffer:
            chunks.extend(_window_chunks(buffer, section_number, section_title, len(chunks)))
            buffer.clear()

    for block in blocks[skip:]:
        text = block.text.strip()
        heading = _HEADING_RE.match(text) if block.is_heading or len(text) < 90 else None
        if block.is_heading or (heading and not text.endswith(".")):
            flush()
            if heading:
                section_number, section_title = heading.group("num"), heading.group("title").strip()
            else:
                section_number, section_title = None, text
            section_title = _title_case(section_title)
            continue
        clause = _CLAUSE_RE.match(text)
        if clause:
            flush()
            chunks.append(
                Chunk(
                    ordinal=len(chunks),
                    text=text,
                    section_number=section_number or clause.group("id").split(".")[0],
                    section_title=section_title,
                    clause_id=clause.group("id"),
                    page_start=block.page,
                    page_end=block.page,
                )
            )
        else:
            buffer.append(block)
    flush()
    return chunks


def _title_case(title: str | None) -> str | None:
    if title and title.isupper():
        return title.title()
    return title


def _window_chunks(
    blocks: list[Block], section_number: str | None, section_title: str | None, start: int
) -> list[Chunk]:
    """Split unnumbered paragraphs into overlapping word windows."""
    words: list[tuple[str, int]] = [(w, b.page) for b in blocks for w in b.text.split()]
    if not words:
        return []
    out: list[Chunk] = []
    i = 0
    while i < len(words):
        window = words[i : i + MAX_WORDS]
        out.append(
            Chunk(
                ordinal=start + len(out),
                text=" ".join(w for w, _ in window),
                section_number=section_number,
                section_title=section_title,
                clause_id=None,
                page_start=window[0][1],
                page_end=window[-1][1],
            )
        )
        if i + MAX_WORDS >= len(words):
            break
        i += MAX_WORDS - OVERLAP_WORDS
    return out


def contextual_text(doc_title: str, chunk: Chunk) -> str:
    """Text used for indexing: the clause prefixed with its document and section titles.

    Short clauses such as 'Passwords must be at least 14 characters long.' lose
    their context when embedded alone; the prefix restores it.
    """
    parts = [doc_title]
    if chunk.section_title:
        parts.append(chunk.section_title)
    return " > ".join(parts) + ": " + chunk.text
