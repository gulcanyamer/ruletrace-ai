from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ruletrace.api.main import create_app
from ruletrace.config import REPO_ROOT, EmbeddingBackend, Settings
from ruletrace.retrieval.embeddings import HashingEmbedder
from ruletrace.retrieval.index import ChunkRecord
from ruletrace.services import RuleTraceService

DEMO_DIR = REPO_ROOT / "data" / "demo" / "documents"


def make_record(
    text: str, doc_code: str = "POL-TST-001", clause_id: str = "1.1", **kw
) -> ChunkRecord:
    defaults = dict(
        chunk_id=f"{doc_code}-{clause_id}",
        document_id=kw.pop("document_id", doc_code),
        doc_code=doc_code,
        doc_title="Test Policy",
        doc_type="policy",
        version="1.0",
        effective_date=date(2025, 1, 1),
        status="Active",
        is_latest=True,
        filename="test.pdf",
        file_format="pdf",
        text=f"{clause_id} {text}",
        index_text=f"Test Policy: {clause_id} {text}",
        section_number=clause_id.split(".")[0],
        section_title="Rules",
        clause_id=clause_id,
        page_start=1,
        page_end=1,
        injection_flags=(),
        topics=(),
    )
    defaults.update(kw)
    return ChunkRecord(**defaults)


@pytest.fixture(scope="session")
def demo_service(tmp_path_factory: pytest.TempPathFactory) -> RuleTraceService:
    """A service loaded with the demo corpus, using the fast hashing embedder."""
    data_dir: Path = tmp_path_factory.mktemp("ruletrace")
    settings = Settings(data_dir=data_dir, embedding_backend=EmbeddingBackend.HASHING)
    service = RuleTraceService(settings, embedder=HashingEmbedder())
    service.startup()
    return service


@pytest.fixture()
def api_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path, embedding_backend=EmbeddingBackend.HASHING, max_upload_mb=1
    )
    service = RuleTraceService(settings, embedder=HashingEmbedder())
    with TestClient(create_app(settings, service)) as client:
        yield client
