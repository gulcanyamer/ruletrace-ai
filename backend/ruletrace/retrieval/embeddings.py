"""Embedding backends behind one small interface.

All backends return L2-normalised float32 vectors, so cosine similarity is a dot product.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Protocol

import numpy as np

from ruletrace.config import EmbeddingBackend, Settings
from ruletrace.errors import ProviderUnavailableError
from ruletrace.text import tokenize

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str
    multilingual: bool

    def encode(self, texts: list[str]) -> np.ndarray: ...


def _normalise(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vectors / norms).astype(np.float32)


class WordLlamaEmbedder:
    """Static token embeddings distilled from an LLM's embedding table (WordLlama).

    Weights ship inside the pip package (~16 MB), so this runs fully offline and
    fast on CPU. It is weaker than a transformer encoder, especially for Turkish.
    """

    def __init__(self) -> None:
        import wordllama
        from wordllama import WordLlama

        # The package bundles its files; point the cache at the package directory
        # so no download is attempted.
        self._model = WordLlama.load(
            cache_dir=Path(wordllama.__file__).parent, disable_download=True
        )
        self.name = "wordllama/l2_supercat-256"
        self.multilingual = False

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 256), dtype=np.float32)
        return _normalise(np.asarray(self._model.embed(texts), dtype=np.float32))


class SentenceTransformerEmbedder:
    """Transformer sentence encoder (e.g. multilingual MiniLM). Requires the 'neural' extra."""

    def __init__(self, model_name: str) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ProviderUnavailableError(
                "sentence-transformers is not installed. Install with: uv sync --extra neural"
            ) from exc
        self._model = SentenceTransformer(model_name)
        self.name = model_name
        self.multilingual = any(
            k in model_name.lower() for k in ("multilingual", "m3", "labse", "e5")
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vectors, dtype=np.float32)


class HashingEmbedder:
    """Deterministic feature-hashing bag of words. No semantics; used for fast tests."""

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim
        self.name = f"hashing-{dim}"
        self.multilingual = False

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in tokenize(text):
                h = int(hashlib.md5(token.encode()).hexdigest(), 16)
                out[row, h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
        return _normalise(out)


def create_embedder(settings: Settings) -> Embedder:
    backend = settings.embedding_backend
    logger.info("loading embedder backend=%s", backend.value)
    if backend == EmbeddingBackend.WORDLLAMA:
        return WordLlamaEmbedder()
    if backend == EmbeddingBackend.SENTENCE_TRANSFORMERS:
        return SentenceTransformerEmbedder(settings.embedding_model)
    return HashingEmbedder()
