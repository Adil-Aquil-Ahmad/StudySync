from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.api.routes.syllabus import _active_enrollment
from app.core.database import get_db
from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.syllabus_import import ExtractedSyllabus, SyllabusImportConfirmRequest, SyllabusImportResult
from app.services.llm_service import get_llm_service
from app.services.syllabus_import_service import extract_syllabus_from_file

router = APIRouter(prefix="/syllabus/import", tags=["syllabus-import"])

ALLOWED_MIME_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}


@router.post("/preview", response_model=ExtractedSyllabus)
async def preview_import(
    file: UploadFile,
    current: Student = Depends(get_current_student),
) -> ExtractedSyllabus:
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF, PNG, JPEG, or WEBP files are supported.",
        )

    file_bytes = await file.read()
    llm = get_llm_service()

    try:
        return await run_in_threadpool(extract_syllabus_from_file, llm, file_bytes, file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Syllabus extraction is temporarily unavailable: {exc}",
        ) from exc


@router.post("/confirm", response_model=SyllabusImportResult, status_code=status.HTTP_201_CREATED)
def confirm_import(
    payload: SyllabusImportConfirmRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> SyllabusImportResult:
    enrollment = _active_enrollment(current, db)

    subject = (
        db.query(Subject)
        .filter(
            Subject.student_id == current.id,
            Subject.course == enrollment.course,
            Subject.semester == enrollment.semester,
            Subject.code == payload.subject_code,
        )
        .first()
    )
    if subject is None:
        subject = Subject(
            student_id=current.id,
            course=enrollment.course,
            semester=enrollment.semester,
            name=payload.subject_name,
            code=payload.subject_code,
        )
        db.add(subject)
        db.flush()

    existing_max_order = (
        db.query(SyllabusTopic)
        .filter(SyllabusTopic.subject_id == subject.id)
        .order_by(SyllabusTopic.order.desc())
        .first()
    )
    next_order = (existing_max_order.order + 1) if existing_max_order else 1

    topics_created = 0
    for module in payload.modules:
        for topic in module.topics:
            db.add(
                SyllabusTopic(
                    subject_id=subject.id,
                    title=topic.title,
                    order=next_order,
                    description=topic.description or None,
                    module=module.module_name,
                )
            )
            next_order += 1
            topics_created += 1

    db.commit()

    return SyllabusImportResult(subject_id=subject.id, topics_created=topics_created)
