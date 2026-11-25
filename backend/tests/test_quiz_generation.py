import json

import pytest

from app.services.llm_service import LLMService
from app.services.quiz_generation_service import generate_quiz_questions
from tests.conftest import signup

SAMPLE_GENERATED = {
    "questions": [
        {
            "text": "Which normal form removes partial dependencies?",
            "type": "mcq",
            "options": ["1NF", "2NF", "3NF", "BCNF"],
            "correct_answer": "2NF",
            "tolerance": None,
            "difficulty": "easy",
        },
        {
            "text": "How many ACID properties are there?",
            "type": "numerical",
            "options": None,
            "correct_answer": "4",
            "tolerance": 0,
            "difficulty": "medium",
        },
        {
            "text": "Explain why normalization reduces redundancy.",
            "type": "short_answer",
            "options": None,
            "correct_answer": "It splits data into related tables so each fact is stored once.",
            "tolerance": None,
            "difficulty": "hard",
        },
    ]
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


def test_generate_quiz_questions_parses_clean_json():
    llm = StubLLMService(json.dumps(SAMPLE_GENERATED))
    result = generate_quiz_questions(llm, "Normalization", "1NF-3NF")
    assert len(result.questions) == 3
    assert result.questions[0].type == "mcq"
    assert result.questions[0].correct_answer == "2NF"


def test_generate_quiz_questions_strips_markdown_code_fences():
    fenced = f"```json\n{json.dumps(SAMPLE_GENERATED)}\n```"
    llm = StubLLMService(fenced)
    result = generate_quiz_questions(llm, "Normalization", "1NF-3NF")
    assert len(result.questions) == 3


def test_generate_quiz_questions_raises_clear_error_on_invalid_json():
    llm = StubLLMService("not valid json at all")
    with pytest.raises(ValueError, match="Could not parse"):
        generate_quiz_questions(llm, "Normalization", "1NF-3NF")


def test_generate_route_creates_quiz_with_questions(client, db_session, seeded_quiz, monkeypatch):
    stub = StubLLMService(json.dumps(SAMPLE_GENERATED))
    monkeypatch.setattr("app.api.routes.quizzes.get_llm_service", lambda: stub)

    token = seeded_quiz["token"]
    topic = seeded_quiz["topic"]
    response = client.post(
        "/quizzes/generate", headers={"Authorization": f"Bearer {token}"}, json={"topic_id": topic.id}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == f"{topic.title} Quiz"
    assert len(body["questions"]) == 3
    # never expose correct_answer on the generated quiz's questions either
    assert all("correct_answer" not in q for q in body["questions"])

    from app.models.question import Question

    saved_questions = db_session.query(Question).filter(Question.quiz_id == body["id"]).all()
    assert len(saved_questions) == 3
    assert {q.type for q in saved_questions} == {"mcq", "numerical", "short_answer"}


def test_generate_route_returns_404_for_missing_topic(client):
    token = signup(client)
    response = client.post(
        "/quizzes/generate", headers={"Authorization": f"Bearer {token}"}, json={"topic_id": 999999}
    )
    assert response.status_code == 404


def test_generate_route_returns_503_when_llm_fails(client, seeded_quiz, monkeypatch):
    class FailingLLM(StubLLMService):
        def generate(self, prompt, context, **kwargs):
            raise RuntimeError("LLM is down")

    monkeypatch.setattr("app.api.routes.quizzes.get_llm_service", lambda: FailingLLM(""))

    token = seeded_quiz["token"]
    topic = seeded_quiz["topic"]
    response = client.post(
        "/quizzes/generate", headers={"Authorization": f"Bearer {token}"}, json={"topic_id": topic.id}
    )
    assert response.status_code == 503
