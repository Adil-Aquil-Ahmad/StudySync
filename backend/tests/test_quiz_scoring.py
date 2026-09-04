from app.api.routes.quizzes import _score_answer
from tests.conftest import signup


def test_score_answer_mcq_exact_match(seeded_quiz):
    mcq = seeded_quiz["mcq"]
    assert _score_answer(mcq, "2NF") == (True, False)
    assert _score_answer(mcq, "3NF") == (False, False)
    assert _score_answer(mcq, " 2NF ") == (True, False)  # whitespace tolerant


def test_score_answer_numerical_within_tolerance(seeded_quiz):
    numerical = seeded_quiz["numerical"]
    assert _score_answer(numerical, "4") == (True, False)
    assert _score_answer(numerical, "5") == (False, False)


def test_score_answer_numerical_malformed_input_marked_incorrect_not_crash(seeded_quiz):
    numerical = seeded_quiz["numerical"]
    assert _score_answer(numerical, "not a number") == (False, False)


def test_score_answer_short_answer_is_pending_review(seeded_quiz):
    short_answer = seeded_quiz["short_answer"]
    is_correct, pending = _score_answer(short_answer, "some free text")
    assert is_correct is None
    assert pending is True


def test_quiz_detail_never_exposes_correct_answer(client, seeded_quiz):
    token = signup(client)
    response = client.get(
        f"/quizzes/{seeded_quiz['quiz'].id}", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    body = response.text
    assert "correct_answer" not in body
    assert "2NF" not in body or "2NF" in [o for q in response.json()["questions"] for o in (q["options"] or [])]


def test_submit_attempt_scores_server_side_and_excludes_pending_from_denominator(client, seeded_quiz):
    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id

    response = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={
            "answers": [
                {"question_id": seeded_quiz["mcq"].id, "answer": "2NF"},  # correct
                {"question_id": seeded_quiz["numerical"].id, "answer": "999"},  # wrong
                {"question_id": seeded_quiz["short_answer"].id, "answer": "free text"},  # pending review
            ]
        },
    )
    assert response.status_code == 201
    body = response.json()
    # 1 correct out of 2 graded questions (short-answer excluded) = 50%
    assert body["score"] == 50.0

    results_by_question = {r["question_id"]: r for r in body["results"]}
    assert results_by_question[seeded_quiz["mcq"].id]["is_correct"] is True
    assert results_by_question[seeded_quiz["mcq"].id]["correct_answer"] == "2NF"
    assert results_by_question[seeded_quiz["numerical"].id]["is_correct"] is False
    assert results_by_question[seeded_quiz["short_answer"].id]["is_correct"] is None
    assert results_by_question[seeded_quiz["short_answer"].id]["correct_answer"] is None


def test_submit_attempt_client_cannot_forge_score(client, seeded_quiz):
    """The API only accepts {question_id, answer} - there is no client-suppliable score/is_correct field."""
    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id

    response = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={
            "answers": [
                {"question_id": seeded_quiz["mcq"].id, "answer": "3NF", "is_correct": True, "score": 100}
            ]
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["score"] == 0.0  # server recomputed it: "3NF" is wrong
