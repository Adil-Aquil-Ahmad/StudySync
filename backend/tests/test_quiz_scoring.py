from app.api.routes.quizzes import _score_answer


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
    token = seeded_quiz["token"]
    response = client.get(
        f"/quizzes/{seeded_quiz['quiz'].id}", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    body = response.text
    assert "correct_answer" not in body
    assert "2NF" not in body or "2NF" in [o for q in response.json()["questions"] for o in (q["options"] or [])]


def test_submit_attempt_scores_server_side_and_excludes_pending_from_denominator(client, seeded_quiz):
    token = seeded_quiz["token"]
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
    token = seeded_quiz["token"]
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


def _topic_status(client, headers, topic_id):
    syllabus = client.get("/syllabus/me", headers=headers).json()
    return next(t["status"] for s in syllabus["subjects"] for t in s["topics"] if t["id"] == topic_id)


def test_submit_attempt_marks_topic_in_progress_when_score_not_high_enough(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id
    topic = seeded_quiz["topic"]

    response = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={"answers": [{"question_id": seeded_quiz["mcq"].id, "answer": "wrong"}]},
    )
    assert response.json()["eligible_for_completion"] == []
    assert _topic_status(client, headers, topic.id) == "in_progress"


def test_submit_attempt_flags_topic_eligible_for_completion_above_threshold(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id
    topic = seeded_quiz["topic"]

    response = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={
            "answers": [
                {"question_id": seeded_quiz["mcq"].id, "answer": "2NF"},
                {"question_id": seeded_quiz["numerical"].id, "answer": "4"},
                {"question_id": seeded_quiz["short_answer"].id, "answer": "Some explanation"},
            ]
        },
    )
    body = response.json()
    # short answer is still pending LLM review, so only the two auto-graded questions count
    assert body["score"] == 100.0
    assert body["eligible_for_completion"] == [{"topic_id": topic.id, "title": topic.title}]
    # not auto-completed - stays in_progress until the student confirms via the popup
    assert _topic_status(client, headers, topic.id) == "in_progress"


def test_submit_attempt_skips_already_completed_topic(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    quiz_id = seeded_quiz["quiz"].id
    topic = seeded_quiz["topic"]

    client.patch(f"/syllabus/topics/{topic.id}/progress", json={"status": "completed"}, headers=headers)

    response = client.post(
        f"/quizzes/{quiz_id}/attempts",
        headers=headers,
        json={"answers": [{"question_id": seeded_quiz["mcq"].id, "answer": "2NF"}]},
    )
    assert response.json()["eligible_for_completion"] == []
    assert _topic_status(client, headers, topic.id) == "completed"
