from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.core.security import hash_password, verify_password
from app.models.student import Student
from app.models.study_lock import DailyStudyGoal
from app.schemas.study_lock import (
    StudyGoalPublic,
    StudyGoalUpdate,
    StudyLockState,
    UnlockRequest,
    UnlockResult,
)
from app.services.study_credit_service import (
    DEFAULT_REQUIRED_MINUTES,
    get_goal,
    record_override,
    refresh_today,
)

router = APIRouter(prefix="/study-lock", tags=["study-lock"])


@router.get("/today", response_model=StudyLockState)
def get_today(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyLockState:
    """The single source of truth for the desktop lock: how much has been earned
    today, and whether the machine should still be held."""
    return StudyLockState(**refresh_today(db, current.id))


@router.get("/goal", response_model=StudyGoalPublic)
def get_my_goal(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyGoalPublic:
    goal = get_goal(db, current.id)
    if goal is None:
        return StudyGoalPublic(
            required_minutes=DEFAULT_REQUIRED_MINUTES, timezone="UTC", enforced=False, has_unlock_code=False
        )
    return StudyGoalPublic(
        required_minutes=goal.required_minutes,
        timezone=goal.timezone,
        enforced=bool(goal.enforced),
        has_unlock_code=bool(goal.unlock_code_hash),
    )


@router.put("/goal", response_model=StudyGoalPublic)
def set_my_goal(
    payload: StudyGoalUpdate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyGoalPublic:
    """Set the daily requirement. Turning enforcement on without an unlock code is
    refused: without one, a bug or an unreachable backend has no escape hatch."""
    goal = get_goal(db, current.id)
    if goal is None:
        goal = DailyStudyGoal(student_id=current.id)
        db.add(goal)

    if payload.unlock_code:
        goal.unlock_code_hash = hash_password(payload.unlock_code)

    if payload.enforced and not goal.unlock_code_hash:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Set a parent unlock code before turning the study lock on.",
        )

    goal.required_minutes = payload.required_minutes
    goal.timezone = payload.timezone
    goal.enforced = 1 if payload.enforced else 0
    db.commit()
    db.refresh(goal)

    return StudyGoalPublic(
        required_minutes=goal.required_minutes,
        timezone=goal.timezone,
        enforced=bool(goal.enforced),
        has_unlock_code=bool(goal.unlock_code_hash),
    )


@router.post("/unlock", response_model=UnlockResult)
def unlock(
    payload: UnlockRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> UnlockResult:
    """Parent override. Recorded so repeated bypasses are visible."""
    goal = get_goal(db, current.id)
    if goal is None or not goal.unlock_code_hash:
        return UnlockResult(unlocked=True, reason="No lock is configured for this account.")

    if not verify_password(payload.unlock_code, goal.unlock_code_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect unlock code.")

    count = record_override(db, current.id)
    return UnlockResult(unlocked=True, reason=f"Unlocked by parent code (override #{count} today).")
