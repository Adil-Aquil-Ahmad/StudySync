from sqlalchemy.orm import Session

from app.models.goal import AcademicGoal, academic_goal_topic
from app.models.progress import StudentTopicProgress


def compute_goal_status(db: Session, student_id: int, topic_ids: list[int]) -> str:
    """A goal is completed once every one of its linked topics is completed for this student."""
    if not topic_ids:
        return "active"
    completed_count = (
        db.query(StudentTopicProgress)
        .filter(
            StudentTopicProgress.student_id == student_id,
            StudentTopicProgress.topic_id.in_(topic_ids),
            StudentTopicProgress.status == "completed",
        )
        .count()
    )
    return "completed" if completed_count == len(topic_ids) else "active"


def sync_goal_completion_for_topic(db: Session, student_id: int, topic_id: int) -> None:
    """Recompute status for every goal of this student that links the given topic."""
    goal_ids = [
        row[0]
        for row in db.query(academic_goal_topic.c.goal_id)
        .join(AcademicGoal, AcademicGoal.id == academic_goal_topic.c.goal_id)
        .filter(academic_goal_topic.c.topic_id == topic_id, AcademicGoal.student_id == student_id)
        .all()
    ]

    for goal_id in goal_ids:
        goal = db.get(AcademicGoal, goal_id)
        linked_topic_ids = [t.id for t in goal.topics]
        goal.status = compute_goal_status(db, student_id, linked_topic_ids)

    db.commit()
