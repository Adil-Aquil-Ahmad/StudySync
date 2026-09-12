from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.models.study_session import StudySession, StudySessionEvent
from app.schemas.study_session import StudySessionEventCreate, StudySessionPublic

router = APIRouter(prefix="/study-sessions", tags=["study-sessions"])


def _get_owned_active_session(db: Session, session_id: int, student_id: int) -> StudySession:
    session = db.get(StudySession, session_id)
    if session is None or session.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found")
    if session.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Study session has already ended")
    return session


@router.get("/me", response_model=list[StudySessionPublic])
def list_my_sessions(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[StudySession]:
    return (
        db.query(StudySession)
        .options(selectinload(StudySession.events))
        .filter(StudySession.student_id == current.id)
        .order_by(StudySession.started_at.desc(), StudySession.id.desc())
        .all()
    )


@router.post("", response_model=StudySessionPublic, status_code=status.HTTP_201_CREATED)
def start_session(current: Student = Depends(get_current_student), db: Session = Depends(get_db)) -> StudySession:
    session = StudySession(student_id=current.id, status="active")
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/{session_id}/events", response_model=StudySessionPublic, status_code=status.HTTP_201_CREATED)
def log_event(
    session_id: int,
    payload: StudySessionEventCreate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudySession:
    session = _get_owned_active_session(db, session_id, current.id)

    db.add(
        StudySessionEvent(
            session_id=session.id,
            type=payload.type,
            title=payload.title,
            reference_id=payload.reference_id,
            score=payload.score,
            duration_seconds=payload.duration_seconds,
        )
    )
    if payload.type == "video":
        session.video_seconds += payload.duration_seconds
    else:
        session.quiz_seconds += payload.duration_seconds

    db.commit()
    db.refresh(session)
    return session


@router.post("/{session_id}/end", response_model=StudySessionPublic)
def end_session(
    session_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudySession:
    session = _get_owned_active_session(db, session_id, current.id)

    session.ended_at = datetime.now(timezone.utc)
    started_at = session.started_at
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    total_seconds = int((session.ended_at - started_at).total_seconds())
    session.idle_seconds = max(0, total_seconds - session.video_seconds - session.quiz_seconds)
    session.status = "ended"

    db.commit()
    db.refresh(session)
    return session
