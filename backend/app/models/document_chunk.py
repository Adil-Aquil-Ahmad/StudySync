from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DocumentChunk(Base):
    """One retrievable passage of a student's own material - the RAG index.

    A chunk points back at the record it was cut from (`source_type` + `source_id`)
    rather than holding a foreign key, because it can come from a book chapter, a Study
    Mode document page or a past-paper question. `source_hash` is the hash of the full
    source text when it was indexed, so a changed source is detected and re-chunked.

    `embedding` is null until the background embedder has run (or when no embedding
    model is configured); retrieval then still works on keyword scoring alone.
    """

    __tablename__ = "document_chunk"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    subject_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    chapter_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
