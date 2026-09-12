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
            max_tokens=2048,
            system=context,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        client = self._require_client()
        response = client.messages.create(
            model=self._settings.llm_model,
            max_tokens=2048,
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
    def __init__(self, api_key: str | None = None) -> None:
        from app.core.config import get_settings

        self._settings = get_settings()
        self._client = None
        key = api_key if api_key is not None else self._settings.gemini_api_key
        if key:
            from google import genai

            self._client = genai.Client(api_key=key)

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
            config=types.GenerateContentConfig(system_instruction=context, max_output_tokens=2048),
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
            config=types.GenerateContentConfig(system_instruction=context, max_output_tokens=2048),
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


class GroqProvider(LLMService):
    def __init__(self) -> None:
        from app.core.config import get_settings

        self._settings = get_settings()

    def _require_api_key(self) -> str:
        if not self._settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not configured. Set it in backend/.env to enable the Groq fallback.")
        return self._settings.groq_api_key

    def _chat_completion(self, messages: list[dict[str, str]]) -> str:
        import httpx

        api_key = self._require_api_key()
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": self._settings.groq_model,
                "messages": messages,
                "max_tokens": 4096,
                # the default groq_model (openai/gpt-oss-*) is a reasoning model that spends
                # tokens on a hidden "reasoning" field before the real answer - low effort
                # keeps that budget small so the actual content doesn't get truncated away.
                "reasoning_effort": "low",
            },
            timeout=30.0,
        )
        if response.status_code == 429:
            raise RuntimeError("Groq's free-tier request limit has been reached.")
        if response.is_error:
            detail = response.json().get("error", {}).get("message", response.text)
            raise RuntimeError(f"Groq request failed: {detail}")

        return response.json()["choices"][0]["message"]["content"]

    def generate(self, prompt: str, context: str) -> str:
        return self._chat_completion([{"role": "system", "content": context}, {"role": "user", "content": prompt}])

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        groq_messages = [{"role": "system", "content": context}]
        groq_messages.extend({"role": m["role"], "content": m["content"]} for m in messages)
        return self._chat_completion(groq_messages)

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        raise RuntimeError("Document extraction isn't supported by the Groq fallback provider.")


class FailoverLLMService(LLMService):
    """Wraps two providers, always calling the currently-active one first.

    When the active provider raises a RuntimeError (our providers use that for
    quota/rate-limit/config failures), this switches the active provider to the other
    one and retries once. The switch persists on this instance, which is cached as a
    singleton by get_llm_service(), so once one provider is exhausted every subsequent
    request uses the other - until IT fails too, at which point control flips back.
    """

    def __init__(self, primary: LLMService, secondary: LLMService, primary_name: str, secondary_name: str):
        self._providers = {primary_name: primary, secondary_name: secondary}
        self._active = primary_name
        self._other = secondary_name

    def _call_with_failover(self, method_name: str, *args):
        try:
            return getattr(self._providers[self._active], method_name)(*args)
        except RuntimeError as primary_error:
            self._active, self._other = self._other, self._active
            try:
                return getattr(self._providers[self._active], method_name)(*args)
            except RuntimeError:
                self._active, self._other = self._other, self._active
                raise primary_error

    def generate(self, prompt: str, context: str) -> str:
        return self._call_with_failover("generate", prompt, context)

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        return self._call_with_failover("chat", messages, context)

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self._call_with_failover("extract_document", prompt, file_bytes, mime_type)


@lru_cache
def get_llm_service() -> LLMService:
    from app.core.config import get_settings

    settings = get_settings()

    gemini_provider: LLMService | None = None
    if settings.gemini_api_key and settings.gemini_api_key_2:
        gemini_provider = FailoverLLMService(
            GeminiProvider(api_key=settings.gemini_api_key),
            GeminiProvider(api_key=settings.gemini_api_key_2),
            "gemini-1",
            "gemini-2",
        )
    elif settings.gemini_api_key:
        gemini_provider = GeminiProvider(api_key=settings.gemini_api_key)

    if gemini_provider is not None and settings.groq_api_key:
        return FailoverLLMService(gemini_provider, GroqProvider(), "gemini", "groq")
    if gemini_provider is not None:
        return gemini_provider
    if settings.groq_api_key:
        return GroqProvider()
    return AnthropicProvider()
