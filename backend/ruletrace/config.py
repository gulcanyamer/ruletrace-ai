"""Application settings loaded from environment variables (prefix RULETRACE_)."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class EmbeddingBackend(StrEnum):
    WORDLLAMA = "wordllama"  # static embeddings bundled with the pip package, fully offline
    SENTENCE_TRANSFORMERS = "sentence-transformers"  # neural, downloads from Hugging Face
    HASHING = "hashing"  # deterministic feature hashing, used in tests


class LLMProvider(StrEnum):
    EXTRACTIVE = "extractive"  # no LLM: answers are composed from verified quotations
    OLLAMA = "ollama"  # local LLM server, data stays on the machine
    OPENAI_COMPATIBLE = "openai_compatible"  # any OpenAI-compatible endpoint, may be external


class RerankerBackend(StrEnum):
    NONE = "none"
    CROSS_ENCODER = "cross-encoder"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RULETRACE_", env_file=".env", extra="ignore")

    data_dir: Path = REPO_ROOT / "var"
    demo_documents_dir: Path = REPO_ROOT / "data" / "demo" / "documents"
    eval_dir: Path = REPO_ROOT / "eval"
    load_demo_on_startup: bool = True

    embedding_backend: EmbeddingBackend = EmbeddingBackend.WORDLLAMA
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    reranker: RerankerBackend = RerankerBackend.NONE
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    llm_provider: LLMProvider = LLMProvider.EXTRACTIVE
    llm_model: str = "qwen2.5:7b-instruct"
    ollama_base_url: str = "http://localhost:11434"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str | None = Field(default=None, repr=False)
    llm_timeout_seconds: float = 120.0

    retrieval_top_k: int = 8
    rrf_k: int = 60
    # Abstention thresholds; tuned on the dev split of the evaluation set only.
    min_query_term_coverage: float = 0.5
    min_dense_similarity: float = 0.35
    # Citation strictness; 1.0 = cite only passages covering as many query terms as the best one.
    evidence_coverage_ratio: float = 1.0

    max_upload_mb: int = 15
    # Public demo: block uploads, deletes and resets so visitors share an unchanging library.
    read_only: bool = False
    # Directory with the exported frontend; when set, the API also serves the UI.
    static_dir: Path | None = None
    cors_origins: list[str] = ["http://localhost:3000"]
    log_level: str = "INFO"
    log_json: bool = False

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'ruletrace.db'}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def sends_data_externally(self) -> bool:
        """True when user documents may leave the machine (shown in the UI)."""
        if self.llm_provider == LLMProvider.OPENAI_COMPATIBLE:
            return True
        if self.llm_provider == LLMProvider.OLLAMA:
            return not _is_local_url(self.ollama_base_url)
        return False


def _is_local_url(url: str) -> bool:
    return any(
        h in url for h in ("localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal", "ollama:")
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
