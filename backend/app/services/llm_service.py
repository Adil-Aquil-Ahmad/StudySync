from abc import ABC, abstractmethod
from functools import lru_cache


class LLMService(ABC):
    @abstractmethod
    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        """Generate a reply.

        `temperature` is optional and exists for grading: marks must be reproducible,
        because they decide whether a chapter counts as complete. Providers that cannot
        set it accept the argument and ignore it.
        """
        ...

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

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        client = self._require_client()
        response = client.messages.create(
            model=self._settings.llm_model,
            max_tokens=2048,
            system=context,
            **({"temperature": temperature} if temperature is not None else {}),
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
            from google.genai import types

            # Without a timeout an overloaded Gemini can hold a request open for minutes
            # (one call was measured at 14 minutes). That blocks a server worker and, under
            # --reload, stalls the whole server until it returns.
            self._client = genai.Client(
                api_key=key,
                http_options=types.HttpOptions(timeout=int(self._settings.llm_request_timeout_seconds * 1000)),
            )

    def _require_client(self):
        if self._client is None:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. Set it in backend/.env to enable the AI mentor."
            )
        return self._client

    def _generate_content_with_retry(self, **kwargs):
        import time

        import httpx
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
            except httpx.TimeoutException as exc:
                # A timed-out call is not retried here: the failover wrapper catches the
                # RuntimeError and moves to the next provider straight away.
                raise RuntimeError(
                    f"Gemini did not respond within {self._settings.llm_request_timeout_seconds:g} seconds."
                ) from exc
            except errors.ServerError as exc:
                # Gemini's free/shared model tier occasionally returns transient 5xx
                # ("high demand") errors - retry a couple of times before giving up.
                last_error = exc
                if attempt < attempts:
                    time.sleep(delay_seconds * attempt)

        raise RuntimeError(
            f"Gemini is temporarily overloaded: {last_error.message or last_error.status}"
        ) from last_error

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        from google.genai import types

        response = self._generate_content_with_retry(
            model=self._settings.llm_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=context,
                # A full question paper (20 questions, each with an answer key and marking
                # points) can run past 4096 tokens and come back as truncated, unparseable
                # JSON. This is only a ceiling - short replies still stop when they are done.
                max_output_tokens=16384,
                **({"temperature": temperature} if temperature is not None else {}),
                # newer flash models "think" by default, spending hidden reasoning tokens out of
                # max_output_tokens before writing the visible answer - for JSON/short answers this
                # can consume the whole budget and leave an empty response (finish_reason=MAX_TOKENS
                # with no text). Disabling it keeps the full budget for the actual output.
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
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
            config=types.GenerateContentConfig(
                system_instruction=context,
                max_output_tokens=4096,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        return response.text

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        from google.genai import types

        response = self._generate_content_with_retry(
            model=self._settings.llm_model,
            contents=[types.Part.from_bytes(data=file_bytes, mime_type=mime_type), prompt],
            config=types.GenerateContentConfig(
                max_output_tokens=8192,
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        return response.text


class GroqProvider(LLMService):
    def __init__(self, api_key: str | None = None) -> None:
        from app.core.config import get_settings

        self._settings = get_settings()
        self._api_key = api_key if api_key is not None else self._settings.groq_api_key

    def _require_api_key(self) -> str:
        if not self._api_key:
            raise RuntimeError("GROQ_API_KEY is not configured. Set it in backend/.env to enable the Groq fallback.")
        return self._api_key

    def _chat_completion(
        self, messages: list[dict[str, str]], temperature: float | None = None
    ) -> str:
        import httpx

        api_key = self._require_api_key()
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": self._settings.groq_model,
                "messages": messages,
                "max_tokens": 4096,
                **({"temperature": temperature} if temperature is not None else {}),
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

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        return self._chat_completion(
            [{"role": "system", "content": context}, {"role": "user", "content": prompt}],
            temperature=temperature,
        )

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

    def _call_with_failover(self, method_name: str, *args, **kwargs):
        try:
            return getattr(self._providers[self._active], method_name)(*args, **kwargs)
        except RuntimeError as primary_error:
            self._active, self._other = self._other, self._active
            try:
                return getattr(self._providers[self._active], method_name)(*args, **kwargs)
            except RuntimeError:
                self._active, self._other = self._other, self._active
                raise primary_error

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        return self._call_with_failover("generate", prompt, context, temperature=temperature)

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        return self._call_with_failover("chat", messages, context)

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError("Reserved for Phase 2")

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self._call_with_failover("extract_document", prompt, file_bytes, mime_type)


def _resolve_active_provider_name(service: LLMService) -> str:
    current = service
    name = "unknown"
    if isinstance(current, ChainLLMService):
        # "gemini-2" is still Gemini for the analytics dashboard.
        return current.active_name.rsplit("-", 1)[0]
    while isinstance(current, FailoverLLMService):
        name = current._active
        current = current._providers[current._active]
    if name == "unknown":
        if isinstance(current, GeminiProvider):
            name = "gemini"
        elif isinstance(current, GroqProvider):
            name = "groq"
        elif isinstance(current, AnthropicProvider):
            name = "anthropic"
    return name


class LoggingLLMService(LLMService):
    """Wraps the resolved provider chain to record every call to llm_call_log for the
    Model Analytics dashboard, without requiring any change to call sites or providers."""

    def __init__(self, inner: LLMService):
        self._inner = inner

    def _log(self, method: str, success: bool, latency_ms: int, error_message: str | None) -> None:
        try:
            from app.core.database import SessionLocal
            from app.models.llm_call_log import LLMCallLog

            provider = _resolve_active_provider_name(self._inner)
            db = SessionLocal()
            try:
                db.add(
                    LLMCallLog(
                        method=method,
                        provider=provider,
                        success=success,
                        latency_ms=latency_ms,
                        error_message=error_message[:2000] if error_message else None,
                    )
                )
                db.commit()
            finally:
                db.close()
        except Exception:
            pass  # logging must never break the actual LLM call

    def _timed_call(self, method: str, fn):
        import time

        start = time.monotonic()
        try:
            result = fn()
        except Exception as exc:
            self._log(method, False, int((time.monotonic() - start) * 1000), str(exc))
            raise
        self._log(method, True, int((time.monotonic() - start) * 1000), None)
        return result

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        return self._timed_call(
            "generate", lambda: self._inner.generate(prompt, context, temperature=temperature)
        )

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        return self._timed_call("chat", lambda: self._inner.chat(messages, context))

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        return self._inner.evaluate_answer(question, student_answer)

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self._timed_call("extract_document", lambda: self._inner.extract_document(prompt, file_bytes, mime_type))


class ChainLLMService(LLMService):
    """Any number of providers, tried in order until one answers.

    Free keys run out daily, so a student may add several Gemini and Groq keys. The
    chain remembers which provider answered last and starts there next time, so an
    exhausted key costs one failed call, not one per request. Providers signal quota,
    timeout and configuration failures with RuntimeError; anything else is a bug and
    propagates unchanged.
    """

    def __init__(self, providers: list[tuple[str, LLMService]]):
        if not providers:
            raise ValueError("ChainLLMService needs at least one provider")
        self._providers = providers
        self._active = 0

    @property
    def active_name(self) -> str:
        return self._providers[self._active][0]

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self._providers]

    def _call(self, method_name: str, *args, **kwargs):
        errors: list[str] = []
        count = len(self._providers)
        for step in range(count):
            index = (self._active + step) % count
            name, provider = self._providers[index]
            try:
                result = getattr(provider, method_name)(*args, **kwargs)
            except RuntimeError as exc:
                errors.append(f"{name}: {exc}")
                continue
            self._active = index
            return result
        raise RuntimeError("Every AI key failed - " + " | ".join(errors))

    def generate(self, prompt: str, context: str, temperature: float | None = None) -> str:
        return self._call("generate", prompt, context, temperature)

    def chat(self, messages: list[dict[str, str]], context: str) -> str:
        return self._call("chat", messages, context)

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        return self._call("evaluate_answer", question, student_answer)

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self._call("extract_document", prompt, file_bytes, mime_type)


def split_keys(*values: str) -> list[str]:
    """Keys from single and comma-separated settings, in order, without repeats."""
    keys: list[str] = []
    for value in values:
        for key in (value or "").replace("\n", ",").split(","):
            key = key.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


def _build_llm_service() -> LLMService:
    from app.core.config import get_settings

    settings = get_settings()

    gemini_keys = split_keys(
        settings.gemini_api_key, settings.gemini_api_key_2, settings.gemini_api_key_3, settings.gemini_api_keys
    )
    groq_keys = split_keys(settings.groq_api_key, settings.groq_api_keys)
    cloud: list[tuple[str, LLMService]] = [
        (f"gemini-{i}", GeminiProvider(api_key=key)) for i, key in enumerate(gemini_keys, start=1)
    ] + [(f"groq-{i}", GroqProvider(api_key=key)) for i, key in enumerate(groq_keys, start=1)]

    # A configured local model comes first: the offline build must never depend on
    # a network call. Cloud providers remain as failover when they are configured.
    if settings.local_llm_base_url:
        from app.services.local_llm_provider import LocalLLMProvider

        local = ("local", LocalLLMProvider())
        providers = [local, *cloud] if settings.prefer_local_llm else [*cloud, local]
        return ChainLLMService(providers)
    if cloud:
        return ChainLLMService(cloud)
    return AnthropicProvider()


@lru_cache
def get_llm_service() -> LLMService:
    return LoggingLLMService(_build_llm_service())
