from datetime import date, datetime, timedelta, timezone

from app.models.attempt import QuizAttempt
from app.models.goal import AcademicGoal
from app.models.mentor import MentorConversation, MentorMessage
from app.models.progress import StudentTopicProgress
from app.models.response import QuestionResponse
from app.services.activity_service import get_recent_activity
from tests.conftest import signup


def _student_id(client, db_session, email):
    token = signup(client, email=email)
    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == email).first()
    return token, student.id


def test_activity_merges_and_sorts_all_event_types(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "activity@example.com")
    now = datetime.now(timezone.utc)

    attempt = QuizAttempt(
        student_id=student_id, quiz_id=seeded_quiz["quiz"].id, score=100, completed_at=now - timedelta(hours=3)
    )
    db_session.add(attempt)
    db_session.flush()
    db_session.add(
        QuestionResponse(
            attempt_id=attempt.id,
            question_id=seeded_quiz["mcq"].id,
            student_answer="2NF",
            is_correct=True,
            pending_review=False,
        )
    )

    db_session.add(
        StudentTopicProgress(
            student_id=student_id,
            topic_id=seeded_quiz["topic"].id,
            status="completed",
            completed_at=now - timedelta(hours=1),
        )
    )

    conversation = MentorConversation(student_id=student_id)
    db_session.add(conversation)
    db_session.flush()
    db_session.add(
        MentorMessage(
            conversation_id=conversation.id, role="user", content="Why?", created_at=now - timedelta(minutes=30)
        )
    )

    db_session.add(
        AcademicGoal(
            student_id=student_id,
            description="Finish OS Unit 2",
            target_date=date(2026, 9, 20),
            status="active",
            updated_at=now,
        )
    )
    db_session.commit()

    activity = get_recent_activity(db_session, student_id)

    assert [item.type for item in activity] == [
        "goal_updated",
        "mentor_question",
        "topic_completed",
        "quiz_completed",
    ]
    assert activity[0].title == "Updated goal: Finish OS Unit 2"
    assert activity[2].title == "Marked topic as complete: Normalization"


def test_activity_empty_for_new_student(client, db_session):
    token, student_id = _student_id(client, db_session, "noactivity@example.com")
    assert get_recent_activity(db_session, student_id) == []
