import json

import pytest

from app.services.llm_service import LLMService
from app.services.youtube_service import classify_video, extract_video_id
from tests.conftest import signup

SAMPLE_METADATA = {
    "title": "Database Normalization 1NF 2NF 3NF explained",
    "description": "A walkthrough of normal forms in DBMS.",
    "channel_title": "CS Basics",
}


class StubLLMService(LLMService):
    def __init__(self, response_text: str):
        self.response_text = response_text
        self.received_prompt = None
        self.received_context = None

    def generate(self, prompt: str, context: str) -> str:
        self.received_prompt = prompt
        self.received_context = context
        return self.response_text

    def chat(self, messages, context: str) -> str:
        raise NotImplementedError

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        raise NotImplementedError


@pytest.mark.parametrize(
    "url_or_id,expected",
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_extract_video_id_handles_common_formats(url_or_id, expected):
    assert extract_video_id(url_or_id) == expected


def test_extract_video_id_raises_on_garbage_input():
    with pytest.raises(ValueError, match="Could not extract"):
        extract_video_id("not a youtube link")


def test_classify_video_parses_clean_json():
    llm = StubLLMService(json.dumps({"classification": "relevant", "reasoning": "Matches the topic."}))
    result = classify_video(llm, "STUDENT CONTEXT", SAMPLE_METADATA)
    assert result["classification"] == "relevant"
    assert "Matches" in result["reasoning"]
    assert llm.received_context == "STUDENT CONTEXT"


def test_classify_video_strips_markdown_code_fences():
    fenced = '```json\n{"classification": "irrelevant", "reasoning": "Unrelated gaming content."}\n```'
    llm = StubLLMService(fenced)
    result = classify_video(llm, "STUDENT CONTEXT", SAMPLE_METADATA)
    assert result["classification"] == "irrelevant"


def test_classify_video_raises_clear_error_on_invalid_json():
    llm = StubLLMService("not valid json at all")
    with pytest.raises(ValueError, match="Could not parse"):
        classify_video(llm, "STUDENT CONTEXT", SAMPLE_METADATA)


def test_classify_video_raises_on_unexpected_classification_value():
    llm = StubLLMService(json.dumps({"classification": "definitely_maybe", "reasoning": "?"}))
    with pytest.raises(ValueError, match="Unexpected classification"):
        classify_video(llm, "STUDENT CONTEXT", SAMPLE_METADATA)


def test_check_video_route_classifies_and_persists(client, db_session, monkeypatch):
    stub = StubLLMService(json.dumps({"classification": "relevant", "reasoning": "Matches DBMS syllabus."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)
    monkeypatch.setattr("app.api.routes.youtube.fetch_video_metadata", lambda video_id: SAMPLE_METADATA)

    token = signup(client)
    response = client.post(
        "/youtube/check",
        headers={"Authorization": f"Bearer {token}"},
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["video_id"] == "dQw4w9WgXcQ"
    assert body["classification"] == "relevant"
    assert body["title"] == SAMPLE_METADATA["title"]

    from app.models.video_check import VideoCheck

    saved = db_session.query(VideoCheck).filter(VideoCheck.video_id == "dQw4w9WgXcQ").first()
    assert saved is not None
    assert saved.classification == "relevant"


def test_check_video_route_rejects_unparseable_url(client):
    token = signup(client)
    response = client.post(
        "/youtube/check",
        headers={"Authorization": f"Bearer {token}"},
        json={"url": "not a youtube link"},
    )
    assert response.status_code == 422


def test_check_video_route_returns_404_when_video_not_found(client, monkeypatch):
    def raise_not_found(video_id):
        raise ValueError("No video found for that ID/URL. It may be private, deleted, or invalid.")

    monkeypatch.setattr("app.api.routes.youtube.fetch_video_metadata", raise_not_found)

    token = signup(client)
    response = client.post(
        "/youtube/check",
        headers={"Authorization": f"Bearer {token}"},
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert response.status_code == 404


def test_check_video_route_returns_503_when_api_key_missing(client, monkeypatch):
    def raise_not_configured(video_id):
        raise RuntimeError("YOUTUBE_API_KEY is not configured.")

    monkeypatch.setattr("app.api.routes.youtube.fetch_video_metadata", raise_not_configured)

    token = signup(client)
    response = client.post(
        "/youtube/check",
        headers={"Authorization": f"Bearer {token}"},
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert response.status_code == 503


def test_list_my_checks_returns_history_for_current_student_only(client, monkeypatch):
    stub = StubLLMService(json.dumps({"classification": "relevant", "reasoning": "Matches syllabus."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)
    monkeypatch.setattr("app.api.routes.youtube.fetch_video_metadata", lambda video_id: SAMPLE_METADATA)

    token_a = signup(client, email="student-a@example.com")
    token_b = signup(client, email="student-b@example.com")

    client.post(
        "/youtube/check",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )

    response = client.get("/youtube/checks/me", headers={"Authorization": f"Bearer {token_b}"})
    assert response.status_code == 200
    assert response.json() == []

    response = client.get("/youtube/checks/me", headers={"Authorization": f"Bearer {token_a}"})
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["video_id"] == "dQw4w9WgXcQ"
