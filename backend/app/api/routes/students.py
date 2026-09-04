from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.schemas.student import StudentPublic, StudentUpdate

router = APIRouter(prefix="/students", tags=["students"])


@router.get("/me", response_model=StudentPublic)
def get_me(current: Student = Depends(get_current_student)) -> Student:
    return current


@router.patch("/me", response_model=StudentPublic)
def update_me(
    payload: StudentUpdate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Student:
    if payload.name is not None:
        current.name = payload.name
    db.commit()
    db.refresh(current)
    return current
