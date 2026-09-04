from datetime import date

from app.models.attempt import QuizAttempt
from app.models.goal import AcademicGoal
from app.models.response import QuestionResponse
from app.services.context_builder import build_context
from tests.conftest import signup


def _student_id(client, db_session, email):
    token = signup(client, email=email)
    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == email).first()
    return token, student.id


def test_context_includes_student_syllabus_and_no_data_placeholders(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "context1@example.com")

    context = build_context(db_session, student_id)

    assert "Test Student" in context
    assert "B.Tech CSE" in context
    assert "Normalization: not_started" in context
    assert "No quiz attempts yet." in context
    assert "None identified yet." in context
    assert "No active goals." in context


def test_context_includes_weak_topics_and_active_goals(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "context2@example.com")
    mcq = seeded_quiz["mcq"]

    for i in range(5):
        attempt = QuizAttempt(student_id=student_id, quiz_id=seeded_quiz["quiz"].id, score=0)
        db_session.add(attempt)
        db_session.flush()
        db_session.add(
            QuestionResponse(
                attempt_id=attempt.id,
                question_id=mcq.id,
                student_answer="x",
                is_correct=(i == 0),
                pending_review=False,
            )
        )
    db_session.add(
        AcademicGoal(
            student_id=student_id,
            description="Master normalization before mid-sem",
            target_date=date(2026, 9, 20),
            status="active",
        )
    )
    db_session.commit()

    context = build_context(db_session, student_id)

    assert "WEAK TOPICS" in context
    assert "Normalization (20.0%)" in context
    assert "Master normalization before mid-sem" in context


def test_context_handles_unknown_student_gracefully(db_session):
    context = build_context(db_session, 99999)
    assert "AI academic mentor" in context
