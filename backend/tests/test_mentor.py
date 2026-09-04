from app.services.llm_service import LLMService
from tests.conftest import signup


class FakeLLMService(LLMService):
    def __init__(self, reply: str = "Here is a personalized explanation."):
        self.reply = reply
        self.received_context = None
        self.received_messages = None

    def generate(self, prompt: str, context: str) -> str:
        return self.reply

    def chat(self, messages, context: str) -> str:
        self.received_messages = messages
        self.received_context = context
        return self.reply

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        raise NotImplementedError


class FailingLLMService(LLMService):
    def generate(self, prompt: str, context: str) -> str:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured.")

    def chat(self, messages, context: str) -> str:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured.")

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        raise NotImplementedError


def test_get_conversation_creates_empty_conversation(client):
    token = signup(client)
    response = client.get("/mentor/messages/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["messages"] == []
    assert body["conversation_id"]


def test_send_message_uses_llm_service_and_persists_history(client, monkeypatch):
    fake = FakeLLMService(reply="Focus on the four ACID properties.")
    monkeypatch.setattr("app.api.routes.mentor.get_llm_service", lambda: fake)

    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/mentor/messages", headers=headers, json={"content": "Explain transactions"})
    assert response.status_code == 201
    body = response.json()
    assert len(body["messages"]) == 2
    assert body["messages"][0]["role"] == "user"
    assert body["messages"][0]["content"] == "Explain transactions"
    assert body["messages"][1]["role"] == "assistant"
    assert body["messages"][1]["content"] == "Focus on the four ACID properties."

    # the context passed to the LLM should include the mentor system instructions
    assert "AI academic mentor" in fake.received_context

    # history persists across calls
    response = client.get("/mentor/messages/me", headers=headers)
    assert len(response.json()["messages"]) == 2


def test_send_message_without_llm_available_returns_503_and_rolls_back(client, db_session, monkeypatch):
    monkeypatch.setattr("app.api.routes.mentor.get_llm_service", lambda: FailingLLMService())

    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/mentor/messages", headers=headers, json={"content": "Hello"})
    assert response.status_code == 503
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]

    # the user message must not have been persisted since the LLM call failed
    response = client.get("/mentor/messages/me", headers=headers)
    assert response.json()["messages"] == []
