from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.enrollment import StudentEnrollment
from app.models.student import Student
from app.schemas.auth import LoginRequest, RefreshRequest, SignupRequest, TokenResponse

def _apply_desktop_lock(db: Session, student: Student) -> None:
    """On a desktop install, a new account starts with the parent's study lock on."""
    from app.core.config import get_settings
    from app.models.study_lock import DailyStudyGoal

    settings = get_settings()
    if not settings.studysync_desktop_pin_hash:
        return
    db.flush()  # assigns student.id
    db.add(DailyStudyGoal(
        student_id=student.id,
        required_minutes=settings.studysync_default_minutes,
        timezone=settings.studysync_timezone or "UTC",
        enforced=1,
        require_quiz=1,
        unlock_code_hash=settings.studysync_desktop_pin_hash,
    ))


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> TokenResponse:
    existing = db.query(Student).filter(Student.email == payload.email).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    student = Student(name=payload.name, email=payload.email, password_hash=hash_password(payload.password))
    student.enrollments.append(
        StudentEnrollment(
            education_level=payload.education_level,
            grade=payload.grade,
            course=payload.course,
            year=payload.year,
            semester=payload.semester,
            academic_year=payload.academic_year,
            active=True,
        )
    )
    db.add(student)
    _apply_desktop_lock(db, student)
    db.commit()
    db.refresh(student)

    return TokenResponse(
        access_token=create_access_token(str(student.id)),
        refresh_token=create_refresh_token(str(student.id)),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    student = db.query(Student).filter(Student.email == payload.email).first()
    if student is None or not verify_password(payload.password, student.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    return TokenResponse(
        access_token=create_access_token(str(student.id)),
        refresh_token=create_refresh_token(str(student.id)),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest) -> TokenResponse:
    student_id = decode_token(payload.refresh_token, expected_type="refresh")
    if student_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    return TokenResponse(
        access_token=create_access_token(student_id),
        refresh_token=create_refresh_token(student_id),
    )
