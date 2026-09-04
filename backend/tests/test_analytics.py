from app.models.attempt import QuizAttempt
from app.models.response import QuestionResponse
from app.services.analytics_service import get_student_analytics
from tests.conftest import signup


def _submit_mcq(db_session, student_id, quiz_id, question_id, is_correct: bool):
    attempt = QuizAttempt(student_id=student_id, quiz_id=quiz_id, score=0)
    db_session.add(attempt)
    db_session.flush()
    db_session.add(
        QuestionResponse(
            attempt_id=attempt.id,
            question_id=question_id,
            student_answer="x",
            is_correct=is_correct,
            pending_review=False,
        )
    )
    db_session.commit()


def _student_id(client, db_session, email):
    token = signup(client, email=email)
    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == email).first()
    return token, student.id


def test_topic_below_min_answered_is_insufficient_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "insufficient@example.com")
    mcq = seeded_quiz["mcq"]

    for _ in range(2):  # below MIN_ANSWERED_FOR_CLASSIFICATION (5)
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, True)

    summary = get_student_analytics(db_session, student_id)
    assert len(summary.topics) == 1
    assert summary.topics[0].classification == "insufficient_data"
    assert summary.weak_topics == []
    assert summary.strong_topics == []


def test_topic_weak_when_accuracy_below_threshold_with_enough_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "weak@example.com")
    mcq = seeded_quiz["mcq"]

    for i in range(5):
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, i == 0)  # 1/5 correct = 20%

    summary = get_student_analytics(db_session, student_id)
    assert summary.topics[0].classification == "weak"
    assert summary.topics[0].accuracy_percent == 20.0
    assert len(summary.weak_topics) == 1


def test_topic_strong_when_accuracy_above_threshold_with_enough_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "strong@example.com")
    mcq = seeded_quiz["mcq"]

    for _ in range(5):
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, True)  # 100%

    summary = get_student_analytics(db_session, student_id)
    assert summary.topics[0].classification == "strong"
    assert len(summary.strong_topics) == 1


def test_no_attempts_returns_empty_analytics(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "empty@example.com")
    summary = get_student_analytics(db_session, student_id)
    assert summary.topics == []
    assert summary.weak_topics == []
    assert summary.strong_topics == []
