from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.goal import AcademicGoal
from app.models.student import Student
from app.schemas.syllabus import GoalCreate, GoalPublic, GoalUpdate

router = APIRouter(prefix="/goals", tags=["goals"])


@router.get("/me", response_model=list[GoalPublic])
def list_my_goals(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[AcademicGoal]:
    return db.query(AcademicGoal).filter(AcademicGoal.student_id == current.id).order_by(AcademicGoal.target_date).all()


@router.post("", response_model=GoalPublic, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AcademicGoal:
    goal = AcademicGoal(
        student_id=current.id, description=payload.description, target_date=payload.target_date, status="active"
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
