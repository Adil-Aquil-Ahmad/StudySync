from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.models.subject import Subject
from app.services import knowledge_service
from app.services.llm_service import get_llm_service

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class BuildRequest(BaseModel):
    subject_id: int | None = None
    # Each chapter is one model call, so a request handles a few and the client repeats.
    limit: int = Field(3, ge=1, le=5)
    rebuild: bool = False


class BuiltChapter(BaseModel):
    topic_id: int
    title: str
    concepts: list[str]


class BuildResponse(BaseModel):
    built: list[BuiltChapter]
    failures: list[str]
    remaining: int


def _check_subject(db: Session, subject_id: int | None, student_id: int) -> None:
    if subject_id is None:
        return
    subject = db.get(Subject, subject_id)
    if subject is None or subject.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")


@router.post("/build", response_model=BuildResponse)
async def build(
    payload: BuildRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> BuildResponse:
    """Extract concepts and prerequisites for chapters that have text but no concepts
    yet. Repeat while `remaining` > 0."""
    _check_subject(db, payload.subject_id, current.id)
    result = await run_in_threadpool(
        knowledge_service.build_pending,
        db,
        get_llm_service(),
        current.id,
        payload.subject_id,
        payload.limit,
        payload.rebuild,
    )
    if result.failures and not result.built:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not analyse any chapter. First error - {result.failures[0]}",
        )
    return BuildResponse(built=result.built, failures=result.failures, remaining=result.remaining)


@router.get("/graph")
def graph(
    subject_id: int | None = Query(None),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict:
    """The knowledge graph as nodes and edges (subject, chapter, concept)."""
    _check_subject(db, subject_id, current.id)
    return knowledge_service.graph_as_json(knowledge_service.load_graph(db, current.id, subject_id))


@router.get("/export")
def export(
    subject_id: int | None = Query(None),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Response:
    """Download the knowledge graph as an Open Knowledge Format (v0.3) bundle (.zip)."""
    _check_subject(db, subject_id, current.id)
    archive = knowledge_service.export_okf(db, current.id, subject_id)
    return Response(
        content=archive,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="studysync-okf.zip"'},
    )
