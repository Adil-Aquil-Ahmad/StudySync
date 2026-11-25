from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.models.study_document import StudyDocument
from app.schemas.study_document import ExplainRequest, ExplainResponse, StudyDocumentPublic
from app.services import rag_service
from app.services.llm_service import get_llm_service
from app.services.study_mode_service import explain_selection, extract_pages

router = APIRouter(prefix="/study-documents", tags=["study-mode"])

ALLOWED_MIME_TYPES = {"application/pdf"}


@router.post("", response_model=StudyDocumentPublic, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyDocument:
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(status_code=415, detail="Only PDF files are supported.")

    file_bytes = await file.read()
    llm = get_llm_service()
    try:
        pages = await run_in_threadpool(extract_pages, llm, file_bytes, file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Document extraction is temporarily unavailable: {exc}"
        ) from exc

    document = StudyDocument(
        student_id=current.id,
        filename=file.filename or "document.pdf",
        mime_type=file.content_type,
        page_count=len(pages),
        pages=pages,
    )
    db.add(document)
    db.commit()
    rag_service.refresh_after_upload(db, current.id, background_tasks)
    db.refresh(document)
    return document


def _get_owned_document(db: Session, document_id: int, student_id: int) -> StudyDocument:
    document = db.get(StudyDocument, document_id)
    if document is None or document.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return document


@router.post("/{document_id}/explain", response_model=ExplainResponse)
def explain(
    document_id: int,
    payload: ExplainRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> ExplainResponse:
    document = _get_owned_document(db, document_id, current.id)
    if payload.page_number > document.page_count:
        raise HTTPException(status_code=422, detail="Page number is out of range for this document.")

    llm = get_llm_service()
    conversation = [{"role": m.role, "content": m.content} for m in payload.conversation]
    try:
        answer, prompt_used = explain_selection(
            llm, document.pages, payload.page_number, payload.selected_text, payload.question, conversation
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Mentor is temporarily unavailable: {exc}") from exc

    return ExplainResponse(answer=answer, prompt_used=prompt_used)
