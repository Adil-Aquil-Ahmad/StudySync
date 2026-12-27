"""Text embeddings for retrieval (RAG).

Kept separate from LLMService on purpose: embeddings are an optional enhancement.
Retrieval always has keyword (BM25) scoring to fall back on, so when no embedding
model is configured - or the configured one is down - everything still works, just
without semantic matching.

Two providers, matching the inference stack:
  * local  - any OpenAI-compatible `/embeddings` route (Ollama, or llama-server started
             with --embeddings), so the student's material never leaves the machine.
  * gemini - Gemini's embedding model, when a cloud key is configured.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

DEFAULT_LOCAL_MODEL = "nomic-embed-text"
DEFAULT_GEMINI_MODEL = "gemini-embedding-001"
GEMINI_DIMENSIONS = 768
BATCH_SIZE = 32
# After a failure, skip embedding for a while so a dead embedding server doesn't add a
# timeout to every mentor message. Keyword retrieval covers the gap.
FAILURE_COOLDOWN_SECONDS = 300


class Embedder(ABC):
    #: Stored alongside each vector. Vectors from different models are not comparable,
    #: so retrieval only scores chunks embedded by the model currently configured.
    name: str

    @abstractmethod
    def _embed(self, texts: list[str], is_query: bool) -> list[list[float]]: ...

    def __init__(self) -> None:
        self._disabled_until = 0.0

    @property
    def available(self) -> bool:
        return time.monotonic() >= self._disabled_until

    def embed(self, texts: list[str], is_query: bool = False) -> list[list[float]] | None:
        """Embed in batches. Returns None (and backs off) on any failure."""
        if not texts or not self.available:
            return None
        start = time.monotonic()
        try:
            vectors: list[list[float]] = []
            for i in range(0, len(texts), BATCH_SIZE):
                vectors.extend(self._embed(texts[i : i + BATCH_SIZE], is_query))
            if len(vectors) != len(texts):
                raise RuntimeError(f"expected {len(texts)} embeddings, got {len(vectors)}")
        except Exception as exc:
            self._disabled_until = time.monotonic() + FAILURE_COOLDOWN_SECONDS
            _log_call(self.name, False, start, str(exc))
            return None
        _log_call(self.name, True, start, None)
        return vectors


class LocalEmbedder(Embedder):
    def __init__(self, base_url: str, model: str, timeout: float = 60.0) -> None:
        super().__init__()
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout
        self.name = f"local:{model}"

    def _embed(self, texts: list[str], is_query: bool) -> list[list[float]]:
        response = httpx.post(
            f"{self._base_url}/embeddings",
            json={"model": self._model, "input": texts},
            timeout=self._timeout,
        )
        response.raise_for_status()
        data = sorted(response.json()["data"], key=lambda item: item.get("index", 0))
        return [item["embedding"] for item in data]


class GeminiEmbedder(Embedder):
    def __init__(self, api_key: str, model: str) -> None:
        super().__init__()
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self.name = f"gemini:{model}"

    def _embed(self, texts: list[str], is_query: bool) -> list[list[float]]:
        from google.genai import types

        result = self._client.models.embed_content(
            model=self._model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT",
                output_dimensionality=GEMINI_DIMENSIONS,
            ),
        )
        return [list(e.values) for e in result.embeddings]


def _log_call(provider: str, success: bool, start: float, error: str | None) -> None:
    """Record the call for the Model Analytics dashboard. Never raises."""
    try:
        from app.core.database import SessionLocal
        from app.models.llm_call_log import LLMCallLog

        db = SessionLocal()
        try:
            db.add(
                LLMCallLog(
                    method="embed",
                    provider=provider.split(":", 1)[0],
                    success=success,
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_message=error[:2000] if error else None,
                )
            )
            db.commit()
        finally:
            db.close()
    except Exception:
        pass


def _build_embedder() -> Embedder | None:
    from app.core.config import get_settings

    settings = get_settings()
    choice = (settings.embedding_provider or "auto").lower()
    if choice == "none":
        return None

    use_local = choice == "local" or (
        choice == "auto" and settings.local_llm_base_url and settings.prefer_local_llm
    )
    if use_local and settings.local_llm_base_url:
        return LocalEmbedder(settings.local_llm_base_url, settings.embedding_model or DEFAULT_LOCAL_MODEL)

    from app.services.llm_service import split_keys

    gemini_keys = split_keys(settings.gemini_api_key, settings.gemini_api_keys)
    if choice in ("auto", "gemini") and gemini_keys:
        return GeminiEmbedder(gemini_keys[0], settings.embedding_model or DEFAULT_GEMINI_MODEL)
    return None


@lru_cache
def get_embedder() -> Embedder | None:
    return _build_embedder()
