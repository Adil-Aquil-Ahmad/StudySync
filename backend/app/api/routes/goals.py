from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.goal import AcademicGoal
from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.syllabus import GoalCreate, GoalPublic, GoalUpdate
from app.services.goal_service import compute_goal_status

router = APIRouter(prefix="/goals", tags=["goals"])


@router.get("/me", response_model=list[GoalPublic])
def list_my_goals(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[AcademicGoal]:
    return (
        db.query(AcademicGoal)
        .options(selectinload(AcademicGoal.topics))
        .filter(AcademicGoal.student_id == current.id)
        .order_by(AcademicGoal.target_date)
        .all()
    )


@router.post("", response_model=GoalPublic, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AcademicGoal:
    topics: list[SyllabusTopic] = []
    if payload.topic_ids:
        topics = (
            db.query(SyllabusTopic)
            .join(Subject, Subject.id == SyllabusTopic.subject_id)
            .filter(SyllabusTopic.id.in_(payload.topic_ids), Subject.student_id == current.id)
            .all()
        )
        if len(topics) != len(set(payload.topic_ids)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or more topics were not found")

    goal = AcademicGoal(
        student_id=current.id,
        description=payload.description,
        target_date=payload.target_date,
        status=compute_goal_status(db, current.id, [t.id for t in topics]),
        topics=topics,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.patch("/{goal_id}", response_model=GoalPublic)
def update_goal(
    goal_id: int,
    payload: GoalUpdate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AcademicGoal:
    goal = db.get(AcademicGoal, goal_id)
    if goal is None or goal.student_id != current.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    goal.status = payload.status
    db.commit()
    db.refresh(goal)
    return goal
