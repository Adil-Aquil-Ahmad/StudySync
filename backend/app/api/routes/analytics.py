from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.schemas.analytics import AnalyticsSummary
from app.services.analytics_service import get_student_analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/me", response_model=AnalyticsSummary)
def get_my_analytics(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AnalyticsSummary:
    return get_student_analytics(db, current.id)
