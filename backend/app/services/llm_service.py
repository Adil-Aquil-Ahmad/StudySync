from abc import ABC, abstractmethod
from functools import lru_cache


class LLMService(ABC):
    @abstractmethod
    def generate(self, prompt: str, context: str) -> str: ...

    @abstractmethod
    def chat(self, messages: list[dict[str, str]], context: str) -> str: ...

    @abstractmethod
    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        """Reserved for Phase 2 LLM-assisted short-answer grading. Not called in Phase 1."""

    @abstractmethod
    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        """Send a PDF/image directly to the model's native document/vision understanding."""


class AnthropicProvider(LLMService):
    def __init__(self) -> None:
        from app.core.config import get_settings

        self._settings = get_settings()
        self._client = None
        if self._settings.anthropic_api_key:
            from anthropic import Anthropic

            self._client = Anthropic(api_key=self._settings.anthropic_api_key)

    def _require_client(self):
        if self._client is None:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not configured. Set it in backend/.env to enable the AI mentor."
            )
        return self._client

    def generate(self, prompt: str, context: str) -> str:
        client = self._require_client()
        response = client.messages.create(
            model=self._settings.llm_model,
            max_tokens=1024,
            system=context,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        client = self._require_client()
        response = client.messages.create(
            model=self._settings.llm_model,
            max_tokens=1024,
            system=context,
            messages=messages,
        )
        return response.content[0].text

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        import base64

        client = self._require_client()
        block_type = "document" if mime_type == "application/pdf" else "image"
        response = client.messages.create(
            model=self._settings.llm_model,
            max_tokens=4096,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": block_type,
                            "source": {
                                "type": "base64",
                                "media_type": mime_type,
                                "data": base64.b64encode(file_bytes).decode("utf-8"),
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
        return response.content[0].text


class GeminiProvider(LLMService):
    def __init__(self) -> None:
        from app.core.config import get_settings

        self._settings = get_settings()
        self._client = None
        if self._settings.gemini_api_key:
            from google import genai

            self._client = genai.Client(api_key=self._settings.gemini_api_key)

    def _require_client(self):
        if self._client is None:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Set it in backend/.env to enable the AI mentor."
            )
        return self._client

    def _generate_content_with_retry(self, **kwargs):
        import time

        from google.genai import errors

        client = self._require_client()
        attempts = 3
        delay_seconds = 2

        last_error = None
        for attempt in range(1, attempts + 1):
            try:
                return client.models.generate_content(**kwargs)
            except errors.ClientError as exc:
                # google.genai's raw str(exc) dumps the entire error details payload
                # (quota metrics, links, etc.) - surface only the clean message.
                if exc.code == 429:
                    raise RuntimeError(
                        "Gemini's free-tier daily request limit has been reached. Try again tomorrow."
                    ) from exc
                raise RuntimeError(f"Gemini request failed: {exc.message or exc.status}") from exc
            except errors.ServerError as exc:
                # Gemini's free/shared model tier occasionally returns transient 5xx
                # ("high demand") errors - retry a couple of times before giving up.
                last_error = exc
                if attempt < attempts:
                    time.sleep(delay_seconds * attempt)

        raise RuntimeError(
            f"Gemini is temporarily overloaded: {last_error.message or last_error.status}"
        ) from last_error

    def generate(self, prompt: str, context: str) -> str:
        from google.genai import types

        response = self._generate_content_with_retry(
            model=self._settings.llm_model,
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=context),
        )
        return response.text

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        from google.genai import types

        contents = [
            types.Content(
                role=("model" if m["role"] == "assistant" else "user"),
                parts=[types.Part(text=m["content"])],
            )
            for m in messages
        ]
        response = self._generate_content_with_retry(
            model=self._settings.llm_model,
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=context),
        )
        return response.text

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        from google.genai import types

        response = self._generate_content_with_retry(
            model=self._settings.llm_model,
            contents=[types.Part.from_bytes(data=file_bytes, mime_type=mime_type), prompt],
        )
        return response.text


@lru_cache
def get_llm_service() -> LLMService:
    from app.core.config import get_settings

    settings = get_settings()
    if settings.gemini_api_key:
        return GeminiProvider()
    return AnthropicProvider()
