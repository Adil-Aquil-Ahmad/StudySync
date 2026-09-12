from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.enrollment import StudentEnrollment
from app.models.progress import StudentTopicProgress
from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.syllabus import SubjectPublic, SyllabusSummary, TopicProgressUpdate, TopicPublic
from app.services.goal_service import sync_goal_completion_for_topic

router = APIRouter(prefix="/syllabus", tags=["syllabus"])


def _active_enrollment(student: Student, db: Session) -> StudentEnrollment:
    enrollment = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student.id, StudentEnrollment.active.is_(True))
        .first()
    )
    if enrollment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active enrollment found")
    return enrollment


@router.get("/me", response_model=SyllabusSummary)
def get_my_syllabus(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> SyllabusSummary:
    _active_enrollment(current, db)

    subjects = (
        db.query(Subject)
        .options(selectinload(Subject.topics))
        .filter(Subject.student_id == current.id)
        .all()
    )

    progress_rows = db.query(StudentTopicProgress).filter(StudentTopicProgress.student_id == current.id).all()
    progress_by_topic = {row.topic_id: row.status for row in progress_rows}

    subject_payloads = []
    total_topics = 0
    completed_topics = 0
    for subject in subjects:
        topic_payloads = []
        for topic in subject.topics:
            topic_status = progress_by_topic.get(topic.id, "not_started")
            total_topics += 1
            if topic_status == "completed":
                completed_topics += 1
            topic_payloads.append(
                TopicPublic(
                    id=topic.id,
                    title=topic.title,
                    order=topic.order,
                    description=topic.description,
                    module=topic.module,
                    status=topic_status,
                )
            )
        subject_payloads.append(
            SubjectPublic(id=subject.id, name=subject.name, code=subject.code, topics=topic_payloads)
        )

    completion = (completed_topics / total_topics * 100) if total_topics else 0.0

    return SyllabusSummary(subjects=subject_payloads, overall_completion_percent=round(completion, 1))


@router.patch("/topics/{topic_id}/progress", response_model=TopicPublic)
def update_topic_progress(
    topic_id: int,
    payload: TopicProgressUpdate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> TopicPublic:
    topic = db.get(SyllabusTopic, topic_id)
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

    subject = db.get(Subject, topic.subject_id)
    if subject is None or subject.student_id != current.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

    progress = (
        db.query(StudentTopicProgress)
        .filter(StudentTopicProgress.student_id == current.id, StudentTopicProgress.topic_id == topic_id)
        .first()
    )
    if progress is None:
        progress = StudentTopicProgress(student_id=current.id, topic_id=topic_id, status=payload.status)
        db.add(progress)
    else:
        progress.status = payload.status

    progress.completed_at = datetime.now(timezone.utc) if payload.status == "completed" else None

    db.commit()
    db.refresh(progress)

    sync_goal_completion_for_topic(db, current.id, topic_id)

    return TopicPublic(
        id=topic.id,
        title=topic.title,
        order=topic.order,
        description=topic.description,
        module=topic.module,
        status=progress.status,
    )
