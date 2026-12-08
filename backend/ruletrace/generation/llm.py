"""LLM provider clients. Only used when RULETRACE_LLM_PROVIDER is not 'extractive'."""

from __future__ import annotations

import json
import logging
from typing import Protocol

import httpx

from ruletrace.config import LLMProvider, Settings
from ruletrace.errors import ProviderUnavailableError

logger = logging.getLogger(__name__)


class LLMClient(Protocol):
    name: str

    def complete_json(self, system: str, user: str) -> dict: ...


def _parse_json(content: str) -> dict:
    content = content.strip()
    if content.startswith("```"):
        content = content.strip("`")
        content = content[content.find("{") :]
    start, end = content.find("{"), content.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("model did not return a JSON object")
    return json.loads(content[start : end + 1])


class OllamaClient:
    """Local LLM through Ollama's /api/chat endpoint. Data stays on the machine."""

    def __init__(self, base_url: str, model: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.name = f"ollama/{model}"

    def complete_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0},
        }
        try:
            resp = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Ollama is not reachable at {self.base_url} ({exc.__class__.__name__}). "
                f"Start it and pull the model: ollama pull {self.model}"
            ) from exc
        return _parse_json(resp.json()["message"]["content"])


class OpenAICompatibleClient:
    """Any OpenAI-compatible chat completions API. Documents are sent to that service."""

    def __init__(self, base_url: str, api_key: str | None, model: str, timeout: float) -> None:
        if not api_key:
            raise ProviderUnavailableError("RULETRACE_OPENAI_API_KEY is not set.")
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model = model
        self.timeout = timeout
        self.name = f"openai-compatible/{model}"

    def complete_json(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"LLM API request failed ({exc.__class__.__name__})."
            ) from exc
        return _parse_json(resp.json()["choices"][0]["message"]["content"])


def create_llm_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == LLMProvider.OLLAMA:
        return OllamaClient(
            settings.ollama_base_url, settings.llm_model, settings.llm_timeout_seconds
        )
    if settings.llm_provider == LLMProvider.OPENAI_COMPATIBLE:
        return OpenAICompatibleClient(
            settings.openai_base_url,
            settings.openai_api_key,
            settings.llm_model,
            settings.llm_timeout_seconds,
        )
    return None
