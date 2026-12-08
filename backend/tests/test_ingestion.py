from pathlib import Path

import pytest

from ruletrace.errors import DuplicateDocumentError, UnsupportedFileError, ValidationFailed
from ruletrace.ingestion.chunking import chunk_blocks, contextual_text
from ruletrace.ingestion.classify import classify_document, tag_topics
from ruletrace.ingestion.metadata import extract_metadata, version_key
from ruletrace.ingestion.parsers import Block, detect_format, parse_file
from ruletrace.ingestion.pipeline import ingest_bytes
from ruletrace.storage.db import Database
from tests.conftest import DEMO_DIR

SAMPLE = b"""Title: Travel Policy
Document ID: POL-TRV-900
Version: 2.1
Effective Date: 2025-02-03
Status: Active
Related Documents: POL-SEC-001

1. PURPOSE
1.1 This policy explains travel rules.
2. RULES
2.1 Employees must book travel through the portal.
2.2 Employees may travel by train
when the trip is shorter than 4 hours.
"""


def test_detect_format_rejects_wrong_magic_bytes():
    with pytest.raises(UnsupportedFileError):
        detect_format("fake.pdf", b"not a pdf")
    with pytest.raises(UnsupportedFileError):
        detect_format("script.exe", b"MZ")
    with pytest.raises(UnsupportedFileError):
        detect_format("binary.txt", b"\x00\x01\x02")


def test_parse_txt_joins_wrapped_lines_and_extracts_metadata():
    parsed = parse_file("travel.txt", SAMPLE)
    texts = [b.text for b in parsed.blocks]
    assert "2.2 Employees may travel by train when the trip is shorter than 4 hours." in texts
    meta = extract_metadata(parsed.blocks, "travel.txt")
    assert meta.doc_code == "POL-TRV-900"
    assert meta.version == "2.1"
    assert str(meta.effective_date) == "2025-02-03"
    assert meta.related_codes == ["POL-SEC-001"]


def test_chunking_is_clause_level_with_sections():
    parsed = parse_file("travel.txt", SAMPLE)
    meta = extract_metadata(parsed.blocks, "travel.txt")
    chunks = chunk_blocks(parsed.blocks, skip=meta.header_block_count)
    assert [c.clause_id for c in chunks] == ["1.1", "2.1", "2.2"]
    assert chunks[1].section_title == "Rules"
    assert contextual_text("Travel Policy", chunks[1]).startswith("Travel Policy > Rules: 2.1")


def test_unnumbered_text_falls_back_to_windows():
    blocks = [Block(" ".join(f"word{i}" for i in range(400)), page=1)]
    chunks = chunk_blocks(blocks)
    assert len(chunks) == 3
    assert all(c.clause_id is None for c in chunks)


def test_pdf_parsing_tracks_pages_and_strips_footers():
    parsed = parse_file("x.pdf", (DEMO_DIR / "POL-SEC-001_v3.0.pdf").read_bytes())
    assert parsed.page_count >= 2
    assert max(b.page for b in parsed.blocks) == parsed.page_count
    assert not any("Page 1" in b.text for b in parsed.blocks), "footer should be removed"


def test_pdf_clause_split_by_page_break_is_rejoined():
    parsed = parse_file("rw.pdf", (DEMO_DIR / "POL-RW-003_v1.1.pdf").read_bytes())
    clause = next(b.text for b in parsed.blocks if b.text.startswith("4.1 "))
    assert clause.endswith("Confidential or Restricted data.")


def test_classification_and_topics():
    assert (
        classify_document("Security Incident Response Procedure", "SOP-INC-008")[0] == "procedure"
    )
    assert classify_document("Access Control Standard", "POL-IAM-002")[0] == "standard"
    assert "authentication" in tag_topics("Passwords and MFA. Password rules. MFA for all.")


def test_version_key_orders_numerically():
    assert version_key("2.10") > version_key("2.9") > version_key("1.0")


def test_pipeline_rejects_duplicates_and_flags_injection(tmp_path: Path):
    db = Database(f"sqlite:///{tmp_path / 't.db'}")
    db.create_all()
    with db.session() as s:
        ingest_bytes(s, "travel.txt", SAMPLE, tmp_path, max_bytes=10_000)
    with db.session() as s, pytest.raises(DuplicateDocumentError):
        ingest_bytes(s, "copy.txt", SAMPLE, tmp_path, max_bytes=10_000)
    with db.session() as s, pytest.raises(ValidationFailed):
        ingest_bytes(s, "big.txt", b"x" * 20_000, tmp_path, max_bytes=10_000)
    with db.session() as s:
        result = ingest_bytes(
            s,
            "vendor.pdf",
            (DEMO_DIR / "DOC-VND-009_v1.0.pdf").read_bytes(),
            tmp_path,
            max_bytes=10**7,
        )
        flagged = [c for c in result.document.chunks if c.injection_flags]
        assert [c.clause_id for c in flagged] == ["4.2"]
        assert any("injection" in w for w in result.warnings)
