import json

from app.services.llm_service import LLMService
from tests.conftest import signup


class StubLLMService(LLMService):
    def __init__(self, extract_response: str = "", chat_response: str = ""):
        self.extract_response = extract_response
        self.chat_response = chat_response

    def generate(self, prompt: str, context: str, **kwargs) -> str:
        raise NotImplementedError

    def chat(self, messages, context: str) -> str:
        return self.chat_response

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self.extract_response


SAMPLE_EXTRACTION = "=== PAGE 1 ===\nMitochondria produce ATP.\n=== PAGE 2 ===\nThe Krebs cycle produces NADH."


def _upload(client, token, extract_response=SAMPLE_EXTRACTION, monkeypatch=None):
    stub = StubLLMService(extract_response=extract_response)
    monkeypatch.setattr("app.api.routes.study_mode.get_llm_service", lambda: stub)
    return client.post(
        "/study-documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("bio.pdf", b"fake-bytes", "application/pdf")},
    )


def test_upload_document_extracts_pages_and_stores_metadata(client, monkeypatch):
    token = signup(client)
    response = _upload(client, token, monkeypatch=monkeypatch)
    assert response.status_code == 201
    body = response.json()
    assert body["filename"] == "bio.pdf"
    assert body["mime_type"] == "application/pdf"
    assert body["page_count"] == 2


def test_upload_document_rejects_unsupported_file_type(client):
    token = signup(client)
    response = client.post(
        "/study-documents",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 415


def test_explain_returns_answer_grounded_in_document(client, monkeypatch):
    token = signup(client)
    document_id = _upload(client, token, monkeypatch=monkeypatch).json()["id"]

    stub = StubLLMService(chat_response="ATP is produced via oxidative phosphorylation.")
    monkeypatch.setattr("app.api.routes.study_mode.get_llm_service", lambda: stub)

    response = client.post(
        f"/study-documents/{document_id}/explain",
        headers={"Authorization": f"Bearer {token}"},
        json={"page_number": 1, "selected_text": "Mitochondria produce ATP"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "ATP is produced via oxidative phosphorylation."
    assert "prompt_used" in body


def test_explain_follow_up_carries_conversation_history(client, monkeypatch):
    token = signup(client)
    document_id = _upload(client, token, monkeypatch=monkeypatch).json()["id"]

    first_stub = StubLLMService(chat_response="First answer.")
    monkeypatch.setattr("app.api.routes.study_mode.get_llm_service", lambda: first_stub)
    first = client.post(
        f"/study-documents/{document_id}/explain",
        headers={"Authorization": f"Bearer {token}"},
        json={"page_number": 1, "selected_text": "Mitochondria produce ATP"},
    ).json()

    follow_up_stub = StubLLMService(chat_response="Follow-up answer.")
    monkeypatch.setattr("app.api.routes.study_mode.get_llm_service", lambda: follow_up_stub)
    response = client.post(
        f"/study-documents/{document_id}/explain",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "page_number": 1,
            "selected_text": "Mitochondria produce ATP",
            "question": "Why does that matter?",
            "conversation": [
                {"role": "user", "content": first["prompt_used"]},
                {"role": "assistant", "content": first["answer"]},
            ],
        },
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "Follow-up answer."


def test_explain_rejects_page_number_out_of_range(client, monkeypatch):
    token = signup(client)
    document_id = _upload(client, token, monkeypatch=monkeypatch).json()["id"]

    response = client.post(
        f"/study-documents/{document_id}/explain",
        headers={"Authorization": f"Bearer {token}"},
        json={"page_number": 99, "selected_text": "anything"},
    )
    assert response.status_code == 422


def test_explain_requires_ownership(client, monkeypatch):
    token = signup(client)
    document_id = _upload(client, token, monkeypatch=monkeypatch).json()["id"]

    other_token = signup(client, email="other-study@example.com")
    response = client.post(
        f"/study-documents/{document_id}/explain",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"page_number": 1, "selected_text": "anything"},
    )
    assert response.status_code == 404
