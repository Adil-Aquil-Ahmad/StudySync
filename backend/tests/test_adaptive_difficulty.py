"""Memory-driven adaptive difficulty (design doc §4.2.3)."""
import json

import pytest

from app.services.difficulty_service import (
    RecentPerformance,
    actual_mix,
    plan_difficulty,
    recent_topic_performance,
    scale_mix,
)
from tests.test_quiz_generation import SAMPLE_GENERATED, StubLLMService


@pytest.mark.parametrize(
    "accuracy, band, mix_of_10",
    [
        (None, "baseline", {"easy": 4, "medium": 4, "hard": 2}),
        (0.0, "eased", {"easy": 7, "medium": 3, "hard": 0}),
        (39.9, "eased", {"easy": 7, "medium": 3, "hard": 0}),
        (40.0, "slightly_eased", {"easy": 5, "medium": 4, "hard": 1}),
        (59.9, "slightly_eased", {"easy": 5, "medium": 4, "hard": 1}),
        (60.0, "hold", {"easy": 3, "medium": 5, "hard": 2}),
        (80.0, "raised", {"easy": 1, "medium": 4, "hard": 5}),
        (100.0, "raised", {"easy": 1, "medium": 4, "hard": 5}),
    ],
)
def test_bands_match_the_design_table(accuracy, band, mix_of_10):
    performance = None if accuracy is None else RecentPerformance(accuracy=accuracy, answered=10)
    plan = plan_difficulty(performance, 10, "Deadlocks")
    assert plan.band == band
    assert plan.mix == mix_of_10
    assert len(plan.slots()) == 10


def test_reason_is_one_explainable_sentence():
    plan = plan_difficulty(RecentPerformance(accuracy=42.0, answered=10), 10, "Deadlocks")
    assert plan.reason == "This set is slightly easier because you scored 42% on Deadlocks last time."
    baseline = plan_difficulty(None, 10, "Deadlocks")
    assert "No quiz history on Deadlocks" in baseline.reason


@pytest.mark.parametrize("count", [1, 3, 5, 7, 10, 12])
def test_scale_mix_always_sums_to_count(count):
    for ratio in [(4, 4, 2), (7, 3, 0), (5, 4, 1), (3, 5, 2), (1, 4, 5)]:
        assert sum(scale_mix(ratio, count).values()) == count


def test_scale_mix_rounds_toward_easier():
    assert scale_mix((7, 3, 0), 5) == {"easy": 4, "medium": 1, "hard": 0}
    assert scale_mix((1, 4, 5), 5) == {"easy": 1, "medium": 2, "hard": 2}
    assert scale_mix((7, 3, 0), 5)["hard"] == 0  # an eased set never gains a hard question


def test_actual_mix_counts_unknown_labels_as_medium():
    assert actual_mix(["easy", "hard", "weird"]) == {"easy": 1, "medium": 1, "hard": 1}


def _submit(client, headers, quiz_id, answers):
    response = client.post(f"/quizzes/{quiz_id}/attempts", headers=headers, json={"answers": answers})
    assert response.status_code == 201, response.text
    return response.json()


def _generate(client, headers, topic_id, monkeypatch):
    stub = StubLLMService(json.dumps(SAMPLE_GENERATED))
    monkeypatch.setattr("app.api.routes.quizzes.get_llm_service", lambda: stub)
    response = client.post("/quizzes/generate", headers=headers, json={"topic_id": topic_id})
    assert response.status_code == 201, response.text
    return response.json(), stub.received_prompt


def test_weak_attempt_makes_the_next_quiz_easier_and_strong_one_harder(client, seeded_quiz, monkeypatch):
    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    topic = seeded_quiz["topic"]
    quiz_id = seeded_quiz["quiz"].id

    # 1. no history -> balanced baseline
    first, prompt = _generate(client, headers, topic.id, monkeypatch)
    assert first["difficulty_band"] == "baseline"
    assert first["target_mix"] == {"easy": 2, "medium": 2, "hard": 1}
    assert "exactly 2 easy, 2 medium and 1 hard" in prompt
    assert "Question 5: hard" in prompt

    # 2. a weak attempt (every answer wrong) -> eased: no hard questions at all
    _submit(client, headers, quiz_id, [
        {"question_id": seeded_quiz["mcq"].id, "answer": "3NF"},
        {"question_id": seeded_quiz["numerical"].id, "answer": "9"},
    ])
    eased, prompt = _generate(client, headers, topic.id, monkeypatch)
    assert eased["difficulty_band"] == "eased"
    assert eased["target_mix"] == {"easy": 4, "medium": 1, "hard": 0}
    assert eased["difficulty_reason"].startswith("This set is easier because you scored 0%")
    assert "hard" not in [line.split(": ")[-1] for line in prompt.splitlines() if "Question " in line]

    # 3. a recovered attempt -> raised. The short answer is still pending grading and
    #    must not count, so the basis is the two objective answers (100%).
    _submit(client, headers, quiz_id, [
        {"question_id": seeded_quiz["mcq"].id, "answer": "2NF"},
        {"question_id": seeded_quiz["numerical"].id, "answer": "4"},
        {"question_id": seeded_quiz["short_answer"].id, "answer": "an explanation"},
    ])
    raised, _ = _generate(client, headers, topic.id, monkeypatch)
    assert raised["difficulty_band"] == "raised"
    assert raised["target_mix"] == {"easy": 1, "medium": 2, "hard": 2}


def test_recent_performance_uses_only_the_latest_attempt_and_this_student(client, db_session, seeded_quiz):
    from tests.conftest import signup

    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    topic = seeded_quiz["topic"]
    quiz_id = seeded_quiz["quiz"].id

    _submit(client, headers, quiz_id, [{"question_id": seeded_quiz["mcq"].id, "answer": "2NF"}])  # 1/3
    _submit(client, headers, quiz_id, [
        {"question_id": seeded_quiz["mcq"].id, "answer": "2NF"},
        {"question_id": seeded_quiz["numerical"].id, "answer": "4"},
    ])  # 2 of 3 graded right, the blank short answer counts as wrong

    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == "student@example.com").first()
    performance = recent_topic_performance(db_session, student.id, topic.id)
    assert performance.answered == 3
    assert performance.accuracy == pytest.approx(66.7)

    signup(client, email="someone-else@example.com")
    other = db_session.query(Student).filter(Student.email == "someone-else@example.com").first()
    assert recent_topic_performance(db_session, other.id, topic.id) is None
