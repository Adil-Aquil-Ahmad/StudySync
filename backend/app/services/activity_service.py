from sqlalchemy.orm import Session

from app.models.attempt import QuizAttempt
from app.models.goal import AcademicGoal
from app.models.mentor import MentorConversation, MentorMessage
from app.models.progress import StudentTopicProgress
from app.models.quiz import Quiz
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.activity import ActivityItem


def get_recent_activity(db: Session, student_id: int, limit: int = 10) -> list[ActivityItem]:
    items: list[ActivityItem] = []

    quiz_rows = (
        db.query(QuizAttempt, Quiz.title)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .filter(QuizAttempt.student_id == student_id, QuizAttempt.completed_at.isnot(None))
        .order_by(QuizAttempt.completed_at.desc())
        .limit(limit)
        .all()
    )
    for attempt, quiz_title in quiz_rows:
        items.append(
            ActivityItem(type="quiz_completed", title=f"Completed quiz: {quiz_title}", timestamp=attempt.completed_at)
        )

    topic_rows = (
        db.query(StudentTopicProgress, SyllabusTopic.title)
        .join(SyllabusTopic, SyllabusTopic.id == StudentTopicProgress.topic_id)
        .filter(
            StudentTopicProgress.student_id == student_id,
            StudentTopicProgress.status == "completed",
            StudentTopicProgress.completed_at.isnot(None),
        )
        .order_by(StudentTopicProgress.completed_at.desc())
        .limit(limit)
        .all()
    )
    for progress, topic_title in topic_rows:
        items.append(
            ActivityItem(
                type="topic_completed", title=f"Marked topic as complete: {topic_title}", timestamp=progress.completed_at
            )
        )

    mentor_rows = (
        db.query(MentorMessage)
        .join(MentorConversation, MentorConversation.id == MentorMessage.conversation_id)
        .filter(MentorConversation.student_id == student_id, MentorMessage.role == "user")
        .order_by(MentorMessage.created_at.desc())
        .limit(limit)
        .all()
    )
    for message in mentor_rows:
        items.append(
            ActivityItem(type="mentor_question", title="Asked a question to AI Mentor", timestamp=message.created_at)
        )

    goal_rows = (
        db.query(AcademicGoal)
        .filter(AcademicGoal.student_id == student_id)
        .order_by(AcademicGoal.updated_at.desc())
        .limit(limit)
        .all()
    )
    for goal in goal_rows:
        items.append(
            ActivityItem(type="goal_updated", title=f"Updated goal: {goal.description}", timestamp=goal.updated_at)
        )

    items.sort(key=lambda item: item.timestamp, reverse=True)
    return items[:limit]
