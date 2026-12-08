"""Metadata extraction from document headers, file names and content."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ruletrace.ingestion.parsers import Block

DOC_CODE_RE = re.compile(r"\b([A-Z]{2,5}-[A-Z]{2,5}-\d{3})\b")
_FIELD_RE = re.compile(r"^(?P<key>[A-Z][A-Za-z ]{1,30}):\s*(?P<value>.+)$")
_VERSION_IN_NAME = re.compile(r"[_\-\s]v(?:ersion)?[_\-\s]?(\d+(?:\.\d+)*)", re.IGNORECASE)
_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

_KEY_ALIASES = {
    "title": "title",
    "document title": "title",
    "document id": "doc_code",
    "document number": "doc_code",
    "version": "version",
    "effective date": "effective_date",
    "effective from": "effective_date",
    "status": "status",
    "owner": "owner",
    "document owner": "owner",
    "supersedes": "supersedes",
    "related documents": "related",
    "references": "related",
}


@dataclass
class DocumentMetadata:
    title: str
    doc_code: str | None = None
    version: str | None = None
    effective_date: date | None = None
    status: str | None = None
    owner: str | None = None
    supersedes: str | None = None
    related_codes: list[str] = field(default_factory=list)
    referenced_codes: list[str] = field(default_factory=list)
    synthetic_notice: bool = False
    header_block_count: int = 0


def extract_metadata(blocks: list[Block], filename: str) -> DocumentMetadata:
    fields: dict[str, str] = {}
    header_count = 0
    synthetic = False
    for i, block in enumerate(blocks[:25]):
        if block.is_heading:
            break
        if "synthetic demo document" in block.text.lower():
            synthetic = True
            header_count = i + 1
            continue
        match = _FIELD_RE.match(block.text)
        if match and match.group("key").lower() in _KEY_ALIASES:
            fields[_KEY_ALIASES[match.group("key").lower()]] = match.group("value").strip()
            header_count = i + 1

    stem = Path(filename).stem
    title = fields.get("title") or _guess_title(blocks) or stem
    doc_code = fields.get("doc_code")
    if not doc_code:
        found = DOC_CODE_RE.search(stem) or DOC_CODE_RE.search(" ".join(b.text for b in blocks[:5]))
        doc_code = found.group(1) if found else None
    version = fields.get("version")
    if not version:
        vm = _VERSION_IN_NAME.search(stem)
        version = vm.group(1) if vm else None

    body = " ".join(b.text for b in blocks[header_count:])
    referenced = sorted({c for c in DOC_CODE_RE.findall(body) if c != doc_code})
    related = DOC_CODE_RE.findall(fields.get("related", ""))

    return DocumentMetadata(
        title=title[:200],
        doc_code=doc_code,
        version=version,
        effective_date=_parse_date(fields.get("effective_date")),
        status=(fields.get("status") or "").capitalize() or None,
        owner=fields.get("owner"),
        supersedes=fields.get("supersedes"),
        related_codes=[c for c in dict.fromkeys(related) if c != doc_code],
        referenced_codes=referenced,
        synthetic_notice=synthetic,
        header_block_count=header_count,
    )


def _guess_title(blocks: list[Block]) -> str | None:
    for block in blocks[:5]:
        text = block.text.strip()
        if 3 <= len(text) <= 120 and not text.endswith(".") and ":" not in text:
            return text
    return None


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    m = _DATE_RE.search(value)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def version_key(version: str | None) -> tuple[int, ...]:
    """Sortable key for dotted version strings ('3.0' > '2.10' > '2.9')."""
    if not version:
        return (0,)
    return tuple(int(p) for p in re.findall(r"\d+", version)) or (0,)
