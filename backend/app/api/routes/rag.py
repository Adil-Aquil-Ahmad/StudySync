from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.services import rag_service

router = APIRouter(prefix="/rag", tags=["rag"])


class RagStatus(BaseModel):
    total_chunks: int
    embedded_chunks: int
    chunks_by_source: dict[str, int]
    embedding_model: str | None
    embedder_available: bool


class RagSearchHit(BaseModel):
    chunk_id: int
    source_type: str
    source_id: int
    title: str
    page: int | None
    text: str
    score: float
    matched_by: list[str]


class RagReindexResult(BaseModel):
    added: int
    updated: int
    removed: int
    unchanged: int
    status: RagStatus


@router.get("/status", response_model=RagStatus)
def status(current: Student = Depends(get_current_student), db: Session = Depends(get_db)) -> RagStatus:
    """How much of the student's material is indexed, and how much is embedded."""
    return RagStatus(**rag_service.index_status(db, current.id))


@router.get("/search", response_model=list[RagSearchHit])
def search(
    background_tasks: BackgroundTasks,
    q: str = Query(..., min_length=1, max_length=2000),
    k: int = Query(5, ge=1, le=20),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[RagSearchHit]:
    """Search the student's own material - the same retrieval the mentor uses."""
    passages = rag_service.retrieve(db, current.id, q, k=k)
    background_tasks.add_task(rag_service.embed_pending_in_background, current.id)
    return [RagSearchHit(**p.__dict__) for p in passages]


@router.post("/reindex", response_model=RagReindexResult)
def reindex(
    background_tasks: BackgroundTasks,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> RagReindexResult:
    """Re-sync the index with the student's current material and queue embedding."""
    stats = rag_service.sync_index(db, current.id)
    background_tasks.add_task(rag_service.embed_pending_in_background, current.id)
    return RagReindexResult(**stats, status=RagStatus(**rag_service.index_status(db, current.id)))
