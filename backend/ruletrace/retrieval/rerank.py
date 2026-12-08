"""Optional cross-encoder reranking.

A cross-encoder reads the query and the passage together, which is more
accurate than comparing two independent embeddings but much slower, so it is
applied only to the top candidates of the first-stage retriever.
"""

from __future__ import annotations

from typing import Protocol

from ruletrace.config import RerankerBackend, Settings
from ruletrace.errors import ProviderUnavailableError


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise ProviderUnavailableError(
                "Cross-encoder reranking needs sentence-transformers: uv sync --extra neural"
            ) from exc
        self._model = CrossEncoder(model_name)
        self.name = model_name

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [float(s) for s in self._model.predict([(query, p) for p in passages])]


def create_reranker(settings: Settings) -> Reranker | None:
    if settings.reranker == RerankerBackend.CROSS_ENCODER:
        return CrossEncoderReranker(settings.reranker_model)
    return None
