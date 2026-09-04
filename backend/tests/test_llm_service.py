import pytest

from app.services.llm_service import FailoverLLMService, LLMService


class FakeProvider(LLMService):
    def __init__(self, name: str, fail: bool = False):
        self.name = name
        self.fail = fail
        self.calls = 0

    def generate(self, prompt: str, context: str) -> str:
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
