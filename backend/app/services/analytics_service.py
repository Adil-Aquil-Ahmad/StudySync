from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.models.response import QuestionResponse
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.analytics import AnalyticsSummary, TopicAnalytics

WEAK_ACCURACY_THRESHOLD = 60.0
MIN_ANSWERED_FOR_CLASSIFICATION = 5


def get_student_analytics(db: Session, student_id: int) -> AnalyticsSummary:
    rows = (
        db.query(
            SyllabusTopic.id.label("topic_id"),
            SyllabusTopic.title.label("topic_title"),
            Subject.name.label("subject_name"),
            func.count(QuestionResponse.id).label("answered_count"),
            func.sum(
                func.coalesce(
                    QuestionResponse.awarded_fraction,
                    case((QuestionResponse.is_correct.is_(True), 1.0), else_=0.0),
                )
            ).label("correct_count"),
        )
        .join(Question, Question.topic_id == SyllabusTopic.id)
        .join(QuestionResponse, QuestionResponse.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == QuestionResponse.attempt_id)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(QuizAttempt.student_id == student_id, QuestionResponse.pending_review.is_(False))
        .group_by(SyllabusTopic.id, SyllabusTopic.title, Subject.name)
        .all()
    )

    topics: list[TopicAnalytics] = []
    for row in rows:
        answered = row.answered_count
        correct = round(row.correct_count or 0.0, 1)
        accuracy = round((correct / answered * 100), 1) if answered else 0.0

        if answered < MIN_ANSWERED_FOR_CLASSIFICATION:
            classification = "insufficient_data"
        elif accuracy < WEAK_ACCURACY_THRESHOLD:
            classification = "weak"
        else:
            classification = "strong"

        topics.append(
            TopicAnalytics(
                topic_id=row.topic_id,
                topic_title=row.topic_title,
                subject_name=row.subject_name,
                answered_count=answered,
                correct_count=correct,
                accuracy_percent=accuracy,
                classification=classification,
            )
        )

    weak_topics = [t for t in topics if t.classification == "weak"]
    strong_topics = [t for t in topics if t.classification == "strong"]

    return AnalyticsSummary(topics=topics, weak_topics=weak_topics, strong_topics=strong_topics)
