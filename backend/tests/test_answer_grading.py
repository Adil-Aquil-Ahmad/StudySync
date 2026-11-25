import json

import pytest
from sqlalchemy.orm import sessionmaker

from app.services.answer_grading_service import grade_short_answer, grade_pending_responses
from app.services.llm_service import LLMService


class StubLLMService(LLMService):
    def __init__(self, response_text: str):
        self.response_text = response_text

    def generate(self, prompt: str, context: str, **kwargs) -> str:
        return self.response_text

    def chat(self, messages, context: str) -> str:
        raise NotImplementedError

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        raise NotImplementedError


def test_grade_short_answer_parses_clean_json():
    llm = StubLLMService(json.dumps({"awarded_fraction": 0.7, "feedback": "Mostly right."}))
    result = grade_short_answer(llm, "Explain 3NF.", "Model answer.", "Student answer.")
    assert result == {"awarded_fraction": 0.7, "feedback": "Mostly right."}


def test_grade_short_answer_clamps_fraction_to_valid_range():
    llm = StubLLMService(json.dumps({"awarded_fraction": 1.5, "feedback": "Overshot."}))
    result = grade_short_answer(llm, "q", "model", "answer")
    assert result["awarded_fraction"] == 1.0


def _submit_attempt_with_pending(client, headers, quiz_id, seeded_quiz):
    return client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={
            "answers": [
                {"question_id": seeded_quiz["mcq"].id, "answer": "2NF"},
                {"question_id": seeded_quiz["short_answer"].id, "answer": "Some explanation"},
                {"question_id": seeded_quiz["numerical"].id, "answer": "4"},
            ]
        },
    )


def test_submit_attempt_grades_pending_short_answer_in_background_and_recomputes_score(
    client, engine, seeded_quiz, monkeypatch
):
    monkeypatch.setattr(
        "app.services.answer_grading_service.SessionLocal", sessionmaker(bind=engine)
    )
    stub = StubLLMService(json.dumps({"awarded_fraction": 0.5, "feedback": "Partially correct."}))
    monkeypatch.setattr("app.services.answer_grading_service.get_llm_service", lambda: stub)

    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id

    submit_response = _submit_attempt_with_pending(client, headers, quiz_id, seeded_quiz)
    assert submit_response.status_code == 201
    initial_body = submit_response.json()
    attempt_id = initial_body["attempt_id"]
    # immediate response still shows the short-answer as pending - grading is async
    short_answer_result = next(
        r for r in initial_body["results"] if r["question_id"] == seeded_quiz["short_answer"].id
    )
    assert short_answer_result["pending_review"] is True

    polled = client.get(f"/quizzes/attempts/{attempt_id}", headers=headers)
    assert polled.status_code == 200
    body = polled.json()
    graded_result = next(r for r in body["results"] if r["question_id"] == seeded_quiz["short_answer"].id)
    assert graded_result["pending_review"] is False
    assert graded_result["awarded_fraction"] == 0.5
    # mcq (1.0) + short answer (0.5) + numerical (1.0) averaged across 3 questions = 83.3%
    assert body["score"] == 83.3


def test_grade_pending_responses_is_resilient_to_llm_failures(client, engine, seeded_quiz, monkeypatch):
    monkeypatch.setattr(
        "app.services.answer_grading_service.SessionLocal", sessionmaker(bind=engine)
    )

    class FailingLLM(StubLLMService):
        def generate(self, prompt, context, **kwargs):
            raise RuntimeError("LLM is down")

    monkeypatch.setattr("app.services.answer_grading_service.get_llm_service", lambda: FailingLLM(""))

    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id

    submit_response = _submit_attempt_with_pending(client, headers, quiz_id, seeded_quiz)
    assert submit_response.status_code == 201
    attempt_id = submit_response.json()["attempt_id"]

    polled = client.get(f"/quizzes/attempts/{attempt_id}", headers=headers)
    body = polled.json()
    short_answer_result = next(
        r for r in body["results"] if r["question_id"] == seeded_quiz["short_answer"].id
    )
    # grading failed - left pending rather than crashing the request
    assert short_answer_result["pending_review"] is True


def test_get_attempt_requires_ownership(client, seeded_quiz):
    from tests.conftest import signup

    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id
    attempt_id = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={"answers": [{"question_id": seeded_quiz["mcq"].id, "answer": "2NF"}]},
    ).json()["attempt_id"]

    other_token = signup(client, email="other-attempt@example.com")
    response = client.get(
        f"/quizzes/attempts/{attempt_id}", headers={"Authorization": f"Bearer {other_token}"}
    )
    assert response.status_code == 404
