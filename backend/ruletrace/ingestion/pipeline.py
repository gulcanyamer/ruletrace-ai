"""Ingestion pipeline: validate -> parse -> extract metadata -> classify -> chunk -> store."""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ruletrace.errors import DuplicateDocumentError, ValidationFailed
from ruletrace.ingestion.chunking import chunk_blocks, contextual_text
from ruletrace.ingestion.classify import classify_document, tag_topics
from ruletrace.ingestion.metadata import extract_metadata
from ruletrace.ingestion.parsers import parse_file
from ruletrace.logging_config import log_event
from ruletrace.security import detect_injection
from ruletrace.storage.models import ChunkRow, DocumentRow
from ruletrace.text import jaccard, normalize, shingles

logger = logging.getLogger(__name__)

NEAR_DUPLICATE_THRESHOLD = 0.85


@dataclass
class IngestResult:
    document: DocumentRow
    warnings: list[str]


def ingest_bytes(
    session: Session,
    filename: str,
    data: bytes,
    uploads_dir: Path,
    *,
    max_bytes: int,
    is_demo: bool = False,
) -> IngestResult:
    safe_name = Path(filename).name  # strip any client-supplied directories
    if len(data) > max_bytes:
        raise ValidationFailed(
            f"'{safe_name}' is {len(data) / 1e6:.1f} MB; the limit is {max_bytes / 1e6:.0f} MB."
        )
    file_hash = hashlib.sha256(data).hexdigest()
    existing = session.scalar(select(DocumentRow).where(DocumentRow.file_sha256 == file_hash))
    if existing:
        raise DuplicateDocumentError(
            f"'{safe_name}' is identical to the already uploaded '{existing.filename}'."
        )

    parsed = parse_file(safe_name, data)
    meta = extract_metadata(parsed.blocks, safe_name)
    body_text = normalize(" ".join(b.text for b in parsed.blocks[meta.header_block_count :]))
    text_hash = hashlib.sha256(body_text.lower().encode()).hexdigest()
    warnings: list[str] = []

    same_text = session.scalar(select(DocumentRow).where(DocumentRow.text_sha256 == text_hash))
    if same_text:
        raise DuplicateDocumentError(
            f"'{safe_name}' has the same text as '{same_text.filename}' (different file format)."
        )
    if meta.doc_code and meta.version:
        same_version = session.scalar(
            select(DocumentRow).where(
                DocumentRow.doc_code == meta.doc_code, DocumentRow.version == meta.version
            )
        )
        if same_version:
            raise DuplicateDocumentError(
                f"{meta.doc_code} version {meta.version} is already in the library "
                f"('{same_version.filename}'). Upload a new version number instead."
            )

    near_dup_id, near_dup_score = _find_near_duplicate(session, body_text, meta.doc_code)
    if near_dup_id:
        warnings.append(
            f"Text overlaps {near_dup_score:.0%} with an existing document; it may be a duplicate."
        )

    doc_type, doc_type_reason = classify_document(meta.title, meta.doc_code)
    doc_id = str(uuid.uuid4())
    suffix = Path(safe_name).suffix.lower()
    uploads_dir.mkdir(parents=True, exist_ok=True)
    stored_path = uploads_dir / f"{doc_id}{suffix}"
    stored_path.write_bytes(data)

    document = DocumentRow(
        id=doc_id,
        doc_code=meta.doc_code,
        title=meta.title,
        version=meta.version,
        effective_date=meta.effective_date,
        status=meta.status,
        owner=meta.owner,
        supersedes=meta.supersedes,
        doc_type=doc_type,
        doc_type_reason=doc_type_reason,
        topics=tag_topics(body_text),
        related_codes=meta.related_codes,
        referenced_codes=meta.referenced_codes,
        filename=safe_name,
        file_format=parsed.file_format,
        stored_path=str(stored_path),
        file_sha256=file_hash,
        text_sha256=text_hash,
        size_bytes=len(data),
        page_count=parsed.page_count,
        word_count=len(body_text.split()),
        is_demo=is_demo,
        synthetic_notice=meta.synthetic_notice,
        near_duplicate_of=near_dup_id,
        near_duplicate_score=near_dup_score,
    )
    for chunk in chunk_blocks(parsed.blocks, skip=meta.header_block_count):
        flags = detect_injection(chunk.text)
        document.chunks.append(
            ChunkRow(
                id=str(uuid.uuid4()),
                ordinal=chunk.ordinal,
                text=chunk.text,
                index_text=contextual_text(meta.title, chunk),
                section_number=chunk.section_number,
                section_title=chunk.section_title,
                clause_id=chunk.clause_id,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                injection_flags=flags,
            )
        )
        if flags:
            warnings.append(
                f"Possible prompt-injection text in section {chunk.clause_id or chunk.ordinal}: "
                f"{', '.join(flags)}. It will be excluded from answers."
            )
    if not document.chunks:
        raise ValidationFailed(f"'{safe_name}' produced no indexable text.")
    session.add(document)
    session.flush()
    log_event(
        logger,
        "document ingested",
        doc_id=doc_id,
        doc_code=meta.doc_code,
        version=meta.version,
        chunks=len(document.chunks),
        format=parsed.file_format,
    )
    return IngestResult(document=document, warnings=warnings)


def _find_near_duplicate(
    session: Session, body_text: str, doc_code: str | None
) -> tuple[str | None, float | None]:
    """Near-duplicate check with word 5-gram Jaccard similarity.

    Versions of the same document (same doc_code) are expected to overlap and are skipped.
    """
    new_shingles = shingles(body_text)
    best: tuple[str | None, float | None] = (None, None)
    for other in session.scalars(select(DocumentRow)):
        if doc_code and other.doc_code == doc_code:
            continue
        other_text = " ".join(c.text for c in other.chunks)
        score = jaccard(new_shingles, shingles(other_text))
        if score >= NEAR_DUPLICATE_THRESHOLD and (best[1] is None or score > best[1]):
            best = (other.id, score)
    return best
