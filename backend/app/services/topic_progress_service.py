from sqlalchemy.orm import Session

from app.models.progress import StudentTopicProgress


def mark_topic_in_progress_if_new(db: Session, student_id: int, topic_id: int) -> None:
    """Upgrade a topic to in_progress only from not_started - never downgrades a
    topic that's already in_progress or completed."""
    progress = (
        db.query(StudentTopicProgress)
        .filter(StudentTopicProgress.student_id == student_id, StudentTopicProgress.topic_id == topic_id)
        .first()
    )
    if progress is None:
        db.add(StudentTopicProgress(student_id=student_id, topic_id=topic_id, status="in_progress"))
    elif progress.status == "not_started":
        progress.status = "in_progress"
