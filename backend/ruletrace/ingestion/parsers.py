"""File parsers that turn PDF, DOCX and TXT files into page-aware text blocks."""

from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ruletrace.errors import UnsupportedFileError, ValidationFailed

SUPPORTED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "txt"}

# Magic numbers: we do not trust the file extension alone.
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"


@dataclass(slots=True)
class Block:
    """A paragraph-like unit of text with its page number (1-based)."""

    text: str
    page: int
    is_heading: bool = False


@dataclass(slots=True)
class ParsedFile:
    file_format: str
    blocks: list[Block]
    page_count: int


def detect_format(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileError(
            f"Unsupported file type '{ext or 'none'}'. Supported: PDF, DOCX, TXT, MD."
        )
    fmt = SUPPORTED_EXTENSIONS[ext]
    if fmt == "pdf" and not data.startswith(_PDF_MAGIC):
        raise UnsupportedFileError("File has a .pdf extension but is not a valid PDF.")
    if fmt == "docx" and not data.startswith(_ZIP_MAGIC):
        raise UnsupportedFileError("File has a .docx extension but is not a valid DOCX archive.")
    if fmt == "txt" and b"\x00" in data[:4096]:
        raise UnsupportedFileError("Text file appears to be binary.")
    return fmt


def parse_file(filename: str, data: bytes) -> ParsedFile:
    if not data:
        raise ValidationFailed("The uploaded file is empty.")
    fmt = detect_format(filename, data)
    if fmt == "pdf":
        parsed = _parse_pdf(data)
    elif fmt == "docx":
        parsed = _parse_docx(data)
    else:
        parsed = _parse_txt(data)
    if not any(b.text.strip() for b in parsed.blocks):
        raise ValidationFailed(
            "No extractable text found. Scanned PDFs need OCR, which is not supported yet."
        )
    return parsed


# ----------------------------------------------------------------------------- PDF

_CLAUSE_START = re.compile(r"^(\d+(?:\.\d+)+)\s+\S")  # 4.2 Employees must ...
_HEADING_START = re.compile(r"^(\d+)\.\s+[A-Z]")  # 4. Password Requirements
_META_START = re.compile(r"^[A-Z][A-Za-z ]{1,30}:\s")  # Document ID: POL-SEC-001


def _parse_pdf(data: bytes) -> ParsedFile:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValidationFailed("Encrypted PDFs are not supported.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ValidationFailed:
        raise
    except Exception as exc:  # pypdf raises many exception types for malformed files
        raise ValidationFailed(f"Could not read PDF: {exc}") from exc

    page_lines = [[ln.strip() for ln in text.splitlines() if ln.strip()] for text in pages]
    boilerplate = _repeated_lines(page_lines)
    blocks: list[Block] = []
    for page_no, lines in enumerate(page_lines, start=1):
        current: Block | None = None
        for line in lines:
            if _normalize_digits(line) in boilerplate:
                continue
            starts_new = bool(
                _CLAUSE_START.match(line) or _HEADING_START.match(line) or _META_START.match(line)
            )
            if current is None or starts_new or current.page != page_no:
                current = Block(
                    text=line, page=page_no, is_heading=bool(_HEADING_START.match(line))
                )
                blocks.append(current)
            else:
                current.text = _join_wrapped(current.text, line)
    return ParsedFile("pdf", _merge_cross_page(blocks), len(pages))


def _normalize_digits(line: str) -> str:
    return re.sub(r"\d+", "#", line.lower())


def _repeated_lines(page_lines: list[list[str]]) -> set[str]:
    """Lines (e.g. footers with page numbers) that repeat on most pages are boilerplate."""
    if len(page_lines) < 2:
        # A one-page document: treat 'Page N' footers as boilerplate anyway.
        return {
            _normalize_digits(ln)
            for lines in page_lines
            for ln in lines
            if re.search(r"\bpage \d+\s*$", ln.lower())
        }
    counts = Counter(_normalize_digits(ln) for lines in page_lines for ln in set(lines))
    threshold = max(2, int(0.6 * len(page_lines)))
    return {ln for ln, c in counts.items() if c >= threshold}


def _join_wrapped(previous: str, line: str) -> str:
    if previous.endswith("-") and line[:1].islower():
        return previous[:-1] + line
    return f"{previous} {line}"


def _merge_cross_page(blocks: list[Block]) -> list[Block]:
    """Re-join a paragraph that was split by a page break.

    A block on a new page continues the previous one when it does not start a
    clause/heading and the previous block did not end a sentence.
    """
    merged: list[Block] = []
    for block in blocks:
        if merged and block.page != merged[-1].page and _continues(merged[-1].text, block.text):
            merged[-1].text = _join_wrapped(merged[-1].text, block.text)
        else:
            merged.append(block)
    return merged


def _continues(previous: str, text: str) -> bool:
    if _CLAUSE_START.match(text) or _HEADING_START.match(text) or _META_START.match(text):
        return False
    return text[:1].islower() or not previous.rstrip().endswith((".", ":", ";", "?", "!"))


# ----------------------------------------------------------------------------- DOCX


def _parse_docx(data: bytes) -> ParsedFile:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise ValidationFailed(f"Could not read DOCX: {exc}") from exc
    blocks: list[Block] = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        is_heading = style.startswith("heading")
        if style == "title":
            text = f"Title: {text}" if not text.lower().startswith("title:") else text
        blocks.append(Block(text=text, page=1, is_heading=is_heading))
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(Block(text=" | ".join(cells), page=1))
    # DOCX has no fixed pages; page numbers are reported as 1 and the UI says so.
    return ParsedFile("docx", blocks, 1)


# ----------------------------------------------------------------------------- TXT


def _parse_txt(data: bytes) -> ParsedFile:
    for encoding in ("utf-8", "utf-16", "cp1254", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    # Form feed characters are treated as page breaks.
    pages = text.split("\f")
    blocks: list[Block] = []
    for page_no, page in enumerate(pages, start=1):
        current: Block | None = None
        for raw in page.splitlines():
            line = " ".join(raw.split())
            if not line:
                current = None  # blank line ends a paragraph
                continue
            is_heading = bool(_HEADING_START.match(line)) or (line.isupper() and len(line) < 80)
            starts_new = is_heading or bool(_CLAUSE_START.match(line) or _META_START.match(line))
            if current is None or starts_new:
                current = Block(text=line, page=page_no, is_heading=is_heading)
                blocks.append(current)
            else:
                current.text = _join_wrapped(current.text, line)
    return ParsedFile("txt", blocks, len(pages))
