from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.schemas.student import ClassChange, StudentPublic, StudentUpdate
from app.services import enrollment_service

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


@router.post("/me/class", response_model=StudentPublic)
def change_class(
    payload: ClassChange,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Student:
    """Move up (or correct) the class or semester. The old one is kept as history, so
    earlier books and results stay with the class they belong to."""
    try:
        enrollment_service.move_to(
            db, current.id, grade=payload.grade, year=payload.year, semester=payload.semester,
            academic_year=payload.academic_year,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.refresh(current)
    return current
