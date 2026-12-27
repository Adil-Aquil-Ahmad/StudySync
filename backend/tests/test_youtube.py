import json

import pytest

from app.services.llm_service import LLMService
from app.services.youtube_service import classify_topic_query, classify_video, extract_video_id, search_videos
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

    def generate(self, prompt: str, context: str, **kwargs) -> str:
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


SAMPLE_SEARCH_RESPONSE = {
    "items": [
        {
            "id": {"videoId": "abc123"},
            "snippet": {
                "title": "Deadlock in Operating Systems Explained",
                "channelTitle": "CS Basics",
                "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/abc123/mqdefault.jpg"}},
            },
        },
        {
            "id": {"videoId": "def456"},
            "snippet": {
                "title": "Banker's Algorithm",
                "channelTitle": "GATE Prep",
                "thumbnails": {"default": {"url": "https://i.ytimg.com/vi/def456/default.jpg"}},
            },
        },
    ]
}


def test_classify_topic_query_parses_clean_json():
    llm = StubLLMService(json.dumps({"relevant": True, "reasoning": "Core OS topic."}))
    result = classify_topic_query(llm, "STUDENT CONTEXT", "deadlocks")
    assert result["relevant"] is True
    assert llm.received_context == "STUDENT CONTEXT"


def test_classify_topic_query_raises_clear_error_on_invalid_json():
    llm = StubLLMService("not valid json at all")
    with pytest.raises(ValueError, match="Could not parse"):
        classify_topic_query(llm, "STUDENT CONTEXT", "deadlocks")


def test_classify_topic_query_raises_on_non_boolean_relevant_value():
    llm = StubLLMService(json.dumps({"relevant": "yes", "reasoning": "?"}))
    with pytest.raises(ValueError, match="Unexpected relevant value"):
        classify_topic_query(llm, "STUDENT CONTEXT", "deadlocks")


def test_search_videos_parses_items_into_flat_results(monkeypatch):
    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return SAMPLE_SEARCH_RESPONSE

    monkeypatch.setattr("app.services.youtube_service.httpx.get", lambda *a, **k: FakeResponse())
    monkeypatch.setattr(
        "app.services.youtube_service.get_settings",
        lambda: type("S", (), {"youtube_api_key": "fake-key", "youtube_api_keys": ""})(),
    )

    results = search_videos("deadlocks")
    assert len(results) == 2
    assert results[0] == {
        "video_id": "abc123",
        "title": "Deadlock in Operating Systems Explained",
        "channel_title": "CS Basics",
        "thumbnail_url": "https://i.ytimg.com/vi/abc123/mqdefault.jpg",
    }
    assert results[1]["thumbnail_url"] == "https://i.ytimg.com/vi/def456/default.jpg"


def test_search_videos_raises_when_api_key_missing(monkeypatch):
    monkeypatch.setattr(
        "app.services.youtube_service.get_settings",
        lambda: type("S", (), {"youtube_api_key": "", "youtube_api_keys": ""})(),
    )
    with pytest.raises(RuntimeError, match="No YouTube key"):
        search_videos("deadlocks")


def test_search_moves_to_the_next_key_when_one_is_used_up(monkeypatch):
    used = []

    class Response:
        def __init__(self, status):
            self.status_code = status
            self.request = None

        def raise_for_status(self):
            pass

        def json(self):
            if self.status_code == 403:
                return {"error": {"errors": [{"reason": "quotaExceeded"}]}}
            return SAMPLE_SEARCH_RESPONSE

    def fake_get(url, params, timeout):
        used.append(params["key"])
        return Response(403 if params["key"] == "spent" else 200)

    monkeypatch.setattr("app.services.youtube_service.httpx.get", fake_get)
    monkeypatch.setattr(
        "app.services.youtube_service.get_settings",
        lambda: type("S", (), {"youtube_api_key": "", "youtube_api_keys": "spent, fresh"})(),
    )
    assert len(search_videos("deadlocks")) == 2
    assert used == ["spent", "fresh"]


def test_search_says_when_every_key_is_used_up(monkeypatch):
    class Spent:
        status_code = 403
        request = None

        def json(self):
            return {"error": {"errors": [{"reason": "quotaExceeded"}]}}

    monkeypatch.setattr("app.services.youtube_service.httpx.get", lambda *a, **k: Spent())
    monkeypatch.setattr(
        "app.services.youtube_service.get_settings",
        lambda: type("S", (), {"youtube_api_key": "a", "youtube_api_keys": "b"})(),
    )
    with pytest.raises(RuntimeError, match="free limit"):
        search_videos("deadlocks")


def test_search_route_returns_results_for_relevant_topic(client, monkeypatch):
    stub = StubLLMService(json.dumps({"relevant": True, "reasoning": "Core OS topic."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)
    monkeypatch.setattr(
        "app.api.routes.youtube.search_videos",
        lambda query, max_results=12: [
            {"video_id": "abc123", "title": "Deadlocks", "channel_title": "CS Basics", "thumbnail_url": "x"}
        ],
    )

    token = signup(client)
    response = client.post(
        "/youtube/search", headers={"Authorization": f"Bearer {token}"}, json={"query": "deadlocks"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["allowed"] is True
    assert len(body["results"]) == 1
    assert body["results"][0]["video_id"] == "abc123"


def test_search_route_enriches_youtube_query_with_matched_subject(client, monkeypatch):
    stub = StubLLMService(
        json.dumps({"relevant": True, "matched_subject": "Operating Systems", "reasoning": "Matches OS."})
    )
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)

    received_queries = []

    def fake_search_videos(query, max_results=12):
        received_queries.append(query)
        return []

    monkeypatch.setattr("app.api.routes.youtube.search_videos", fake_search_videos)

    token = signup(client)
    response = client.post(
        "/youtube/search", headers={"Authorization": f"Bearer {token}"}, json={"query": "deadlocks"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["matched_subject"] == "Operating Systems"
    # The query sent to YouTube now carries the student's course as well as the
    # subject, so a bare topic name cannot pull in off-syllabus videos.
    assert len(received_queries) == 1
    sent = received_queries[0]
    assert sent.startswith("deadlocks")
    assert "Operating Systems" in sent
    assert "B.Tech CSE" in sent


def test_search_route_blocks_irrelevant_topic_without_calling_youtube(client, monkeypatch):
    stub = StubLLMService(json.dumps({"relevant": False, "reasoning": "Entertainment, not academic."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)

    def fail_if_called(query, max_results=12):
        raise AssertionError("search_videos should not be called for a blocked topic")

    monkeypatch.setattr("app.api.routes.youtube.search_videos", fail_if_called)

    token = signup(client)
    response = client.post(
        "/youtube/search", headers={"Authorization": f"Bearer {token}"}, json={"query": "pokemon"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["allowed"] is False
    assert body["results"] == []


def test_search_route_rejects_empty_query(client):
    token = signup(client)
    response = client.post(
        "/youtube/search", headers={"Authorization": f"Bearer {token}"}, json={"query": "   "}
    )
    assert response.status_code == 422


def test_search_route_marks_topic_in_progress_when_topic_id_given(client, seeded_quiz, monkeypatch):
    stub = StubLLMService(json.dumps({"relevant": True, "reasoning": "Matches syllabus."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)
    monkeypatch.setattr("app.api.routes.youtube.search_videos", lambda query, max_results=12: [])

    token = seeded_quiz["token"]
    topic = seeded_quiz["topic"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/youtube/search", headers=headers, json={"query": "normalization", "topic_id": topic.id}
    )
    assert response.status_code == 200

    syllabus = client.get("/syllabus/me", headers=headers).json()
    topic_status = next(t["status"] for s in syllabus["subjects"] for t in s["topics"] if t["id"] == topic.id)
    assert topic_status == "in_progress"


def test_search_route_ignores_topic_id_not_owned_by_student(client, seeded_quiz, monkeypatch):
    stub = StubLLMService(json.dumps({"relevant": True, "reasoning": "Matches syllabus."}))
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: stub)
    monkeypatch.setattr("app.api.routes.youtube.search_videos", lambda query, max_results=12: [])

    other_token = signup(client, email="other-searcher@example.com")
    topic = seeded_quiz["topic"]  # owned by seeded_quiz's own student, not "other"

    response = client.post(
        "/youtube/search",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"query": "normalization", "topic_id": topic.id},
    )
    assert response.status_code == 200  # silently ignored, not an error
