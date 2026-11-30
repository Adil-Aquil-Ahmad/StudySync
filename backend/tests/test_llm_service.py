import pytest

from app.services.llm_service import FailoverLLMService, LLMService


class FakeProvider(LLMService):
    def __init__(self, name: str, fail: bool = False):
        self.name = name
        self.fail = fail
        self.calls = 0

    def generate(self, prompt: str, context: str, **kwargs) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError(f"{self.name} is out of quota")
        return f"{self.name}: {prompt}"

    def chat(self, messages, context: str) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError(f"{self.name} is out of quota")
        return f"{self.name}: chat"

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        self.calls += 1
        if self.fail:
            raise RuntimeError(f"{self.name} is out of quota")
        return f"{self.name}: document"


def test_failover_uses_primary_when_healthy():
    primary = FakeProvider("gemini")
    secondary = FakeProvider("groq")
    service = FailoverLLMService(primary, secondary, "gemini", "groq")

    result = service.generate("hello", "ctx")

    assert result == "gemini: hello"
    assert primary.calls == 1
    assert secondary.calls == 0


def test_failover_switches_to_secondary_when_primary_fails():
    primary = FakeProvider("gemini", fail=True)
    secondary = FakeProvider("groq")
    service = FailoverLLMService(primary, secondary, "gemini", "groq")

    result = service.generate("hello", "ctx")

    assert result == "groq: hello"
    assert primary.calls == 1
    assert secondary.calls == 1


def test_failover_stays_on_secondary_for_subsequent_calls():
    primary = FakeProvider("gemini", fail=True)
    secondary = FakeProvider("groq")
    service = FailoverLLMService(primary, secondary, "gemini", "groq")

    service.generate("first", "ctx")
    primary.fail = False  # gemini "recovers" but shouldn't be tried again yet
    result = service.generate("second", "ctx")

    assert result == "groq: second"
    assert primary.calls == 1  # not retried once switched
    assert secondary.calls == 2


def test_failover_switches_back_when_secondary_recovers_is_no_longer_active():
    primary = FakeProvider("gemini", fail=True)
    secondary = FakeProvider("groq", fail=True)
    service = FailoverLLMService(primary, secondary, "gemini", "groq")

    # both down: original error surfaces, active provider is restored to gemini
    with pytest.raises(RuntimeError, match="gemini is out of quota"):
        service.generate("hello", "ctx")

    # now groq recovers - since active was restored to gemini, gemini is tried first
    # and fails again, so it fails over to groq (now healthy)
    secondary.fail = False
    result = service.generate("hello again", "ctx")
    assert result == "groq: hello again"


def test_failover_applies_to_chat_and_extract_document_too():
    primary = FakeProvider("gemini", fail=True)
    secondary = FakeProvider("groq")
    service = FailoverLLMService(primary, secondary, "gemini", "groq")

    assert service.chat([{"role": "user", "content": "hi"}], "ctx") == "groq: chat"
    assert service.extract_document("prompt", b"bytes", "application/pdf") == "groq: document"


def test_three_tier_chain_tries_second_gemini_key_before_groq():
    """Mirrors get_llm_service()'s nested-failover wiring for two Gemini keys + Groq."""
    gemini_1 = FakeProvider("gemini-1", fail=True)
    gemini_2 = FakeProvider("gemini-2")
    groq = FakeProvider("groq")
    gemini_chain = FailoverLLMService(gemini_1, gemini_2, "gemini-1", "gemini-2")
    service = FailoverLLMService(gemini_chain, groq, "gemini", "groq")

    result = service.generate("hello", "ctx")

    assert result == "gemini-2: hello"
    assert gemini_1.calls == 1
    assert gemini_2.calls == 1
    assert groq.calls == 0


def test_three_tier_chain_falls_back_to_groq_when_both_gemini_keys_fail():
    gemini_1 = FakeProvider("gemini-1", fail=True)
    gemini_2 = FakeProvider("gemini-2", fail=True)
    groq = FakeProvider("groq")
    gemini_chain = FailoverLLMService(gemini_1, gemini_2, "gemini-1", "gemini-2")
    service = FailoverLLMService(gemini_chain, groq, "gemini", "groq")

    result = service.generate("hello", "ctx")

    assert result == "groq: hello"
    assert gemini_1.calls == 1
    assert gemini_2.calls == 1
    assert groq.calls == 1


def test_gemini_chat_builds_a_request_without_error(monkeypatch):
    """Regression: chat() referenced an undefined `temperature`, so every Gemini
    mentor reply failed with a NameError before reaching the API."""
    from app.services.llm_service import GeminiProvider

    provider = GeminiProvider(api_key="")
    captured = {}

    class Response:
        text = "ok"

    def fake_generate(**kwargs):
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr(provider, "_generate_content_with_retry", fake_generate)
    reply = provider.chat([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}], "ctx")
    assert reply == "ok"
    assert [c.role for c in captured["contents"]] == ["user", "model"]


def test_gemini_timeout_becomes_runtime_error_so_failover_moves_on(monkeypatch):
    """Regression: with no timeout an overloaded Gemini held a request for 14 minutes."""
    import httpx

    from app.services.llm_service import GeminiProvider

    provider = GeminiProvider(api_key="test-key")
    calls = []

    def hang(**kwargs):
        calls.append(1)
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(provider._client.models, "generate_content", hang)
    with pytest.raises(RuntimeError, match="did not respond within"):
        provider.generate("p", "c")
    assert len(calls) == 1  # not retried: failover takes over


def test_gemini_client_is_created_with_a_request_timeout():
    from app.services.llm_service import GeminiProvider

    provider = GeminiProvider(api_key="test-key")
    assert provider._client._api_client._http_options.timeout == 60_000
