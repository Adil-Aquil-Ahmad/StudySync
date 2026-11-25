"""The local provider. No model is required: the transport is stubbed."""
import json

import httpx
import pytest

from app.services.local_llm_provider import LocalLLMProvider


class _Response:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=None, response=None)


def _reply(content: str):
    return _Response(payload={"choices": [{"message": {"content": content}}]})


def test_generate_sends_system_and_user_and_returns_the_text(monkeypatch):
    captured = {}

    def fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["payload"] = json
        return _reply("hello")

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1", model="test-model")

    assert provider.generate("do a thing", "you are a tutor") == "hello"
    assert captured["url"].endswith("/chat/completions")
    assert captured["payload"]["model"] == "test-model"
    assert [m["role"] for m in captured["payload"]["messages"]] == ["system", "user"]
    assert captured["payload"]["stream"] is False


def test_a_missing_server_gives_an_actionable_error(monkeypatch):
    def fake_post(url, json=None, timeout=None):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    with pytest.raises(RuntimeError, match="No local model server is reachable"):
        provider.generate("x", "y")


def test_an_http_error_is_surfaced_rather_than_returning_empty(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Response(status_code=500, text="boom"))
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    with pytest.raises(RuntimeError, match="HTTP 500"):
        provider.generate("x", "y")


def test_a_malformed_response_is_surfaced(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Response(payload={"unexpected": True}))
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    with pytest.raises(RuntimeError, match="Unexpected response"):
        provider.generate("x", "y")


def test_chat_preserves_history_order(monkeypatch):
    captured = {}
    monkeypatch.setattr(httpx, "post", lambda url, json=None, timeout=None: (
        captured.update(payload=json) or _reply("ok")
    ))
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    provider.chat([{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}], "ctx")
    assert [m["role"] for m in captured["payload"]["messages"]] == ["system", "user", "assistant"]


def test_grading_clamps_a_model_that_returns_an_impossible_fraction(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _reply(
        json.dumps({"awarded_fraction": 5.0, "feedback": "good"})
    ))
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    assert provider.evaluate_answer("q", "a")["awarded_fraction"] == 1.0


def test_images_are_sent_as_a_data_url(monkeypatch):
    captured = {}
    monkeypatch.setattr(httpx, "post", lambda url, json=None, timeout=None: (
        captured.update(payload=json) or _reply("transcribed")
    ))
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    assert provider.extract_document("read this", b"\x89PNG-bytes", "image/png") == "transcribed"
    parts = captured["payload"]["messages"][0]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_pdf_reaching_the_vision_path_is_rejected_with_guidance():
    """PDFs are parsed locally first; one arriving here is a bug worth naming."""
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9999/v1")

    with pytest.raises(RuntimeError, match="rasterise"):
        provider.extract_document("read", b"%PDF-1.4", "application/pdf")


def test_health_reports_unreachable_without_raising():
    provider = LocalLLMProvider(base_url="http://127.0.0.1:9/v1")
    health = provider.health()
    assert health["reachable"] is False and "error" in health
