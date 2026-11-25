"""Local, offline inference against a llama.cpp-compatible server.

Speaks the OpenAI-compatible HTTP API that both `llama-server` (llama.cpp) and Ollama
expose, so the runtime can be swapped without touching this file. Nothing here reaches
the internet: the base URL is a loopback address.

It implements the same LLMService interface as the cloud providers, so the existing
failover and logging decorators compose over it unchanged.
"""
import base64
import json
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.services.llm_service import LLMService

# CPU inference is slow; a quiz can legitimately take minutes. The timeout is high on
# purpose, because a premature abort wastes the work already done.
DEFAULT_TIMEOUT_SECONDS = 600.0

# Keep generations bounded: on CPU every extra token is real wall-clock time.
DEFAULT_MAX_TOKENS = 1536

DEFAULT_TEMPERATURE = 0.2

# Marking is run at zero temperature. Measured on qwen2.5:3b-instruct, the same answer
# sheet scored 5, 8, 5, 5, 7 out of 10 at temperature 0.2, and 5 every time at 0.0.
GRADING_TEMPERATURE = 0.0


class LocalLLMProvider(LLMService):
    """Talks to a local llama.cpp/Ollama server over the OpenAI-compatible route."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        settings = get_settings()
        self._base_url = (base_url or getattr(settings, "local_llm_base_url", "") or
                          "http://127.0.0.1:8080/v1").rstrip("/")
        self._model = model or getattr(settings, "local_llm_model", "") or "local-model"
        self._timeout = timeout

    # ---------------- transport ----------------

    def _post(
        self,
        messages: list[dict[str, Any]],
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float | None = None,
    ) -> str:
        payload = {
            "model": self._model,
            "messages": messages,
            "max_tokens": max_tokens,
            # Low by default: most calls here must return parseable JSON. Grading passes
            # 0.0 explicitly, because a mark that changes between runs would make chapter
            # completion a matter of luck.
            "temperature": DEFAULT_TEMPERATURE if temperature is None else temperature,
            "stream": False,
        }
        try:
            response = httpx.post(
                f"{self._base_url}/chat/completions", json=payload, timeout=self._timeout
            )
        except httpx.ConnectError as exc:
            raise RuntimeError(
                f"No local model server is reachable at {self._base_url}. "
                "Start llama-server or Ollama, then try again."
            ) from exc

        if response.status_code != 200:
            raise RuntimeError(f"Local model returned HTTP {response.status_code}: {response.text[:300]}")

        data = response.json()
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected response from the local model: {str(data)[:300]}") from exc

    # ---------------- LLMService ----------------

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        return self._post(
            [{"role": "system", "content": context}, {"role": "user", "content": prompt}],
            temperature=temperature,
        )

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        history = [{"role": "system", "content": context}]
        history.extend({"role": m["role"], "content": m["content"]} for m in messages)
        return self._post(history)

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raw = self.generate(
            f"QUESTION: {question}\nSTUDENT ANSWER: {student_answer}\n"
            'Return STRICT JSON: {"awarded_fraction": <0.0-1.0>, "feedback": "one sentence"}',
            "You are grading a student's answer fairly and consistently.",
            temperature=GRADING_TEMPERATURE,
        )
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.DOTALL)
        data = json.loads(cleaned)
        fraction = max(0.0, min(1.0, float(data["awarded_fraction"])))
        return {"awarded_fraction": fraction, "feedback": data.get("feedback", "")}

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        """Vision path, for scans and handwriting.

        Requires a multimodal model (for example Qwen3.5-2B) to be served. A text-only
        model will reject the image part, which surfaces as a clear error rather than
        a silently empty transcription.
        """
        if mime_type == "application/pdf":
            raise RuntimeError(
                "PDFs are parsed locally before reaching the model. "
                "A PDF arriving here means it has no text layer; rasterise its pages first."
            )

        encoded = base64.b64encode(file_bytes).decode("ascii")
        return self._post(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
                    ],
                }
            ],
            max_tokens=2048,
        )

    def health(self) -> dict:
        """Is a local server actually up, and which model is it serving?"""
        try:
            response = httpx.get(f"{self._base_url}/models", timeout=5.0)
            response.raise_for_status()
            models = [m.get("id") for m in response.json().get("data", [])]
            return {"reachable": True, "base_url": self._base_url, "models": models}
        except Exception as exc:
            return {"reachable": False, "base_url": self._base_url, "error": str(exc)}
