from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.schemas.activity import ActivityItem
from app.services.activity_service import get_recent_activity

router = APIRouter(prefix="/activity", tags=["activity"])


@router.get("/me", response_model=list[ActivityItem])
def get_my_activity(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[ActivityItem]:
    return get_recent_activity(db, current.id)
