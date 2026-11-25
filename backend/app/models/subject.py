from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Subject(Base):
    """A unit of study. kind="subject" is a university semester subject whose topics
    come from a syllabus; kind="book" is a school textbook whose topics are chapters
    extracted from the book PDF. Both store their contents as SyllabusTopic rows so
    quizzes, analytics, progress and question papers work identically for either."""

    __tablename__ = "subject"
    __table_args__ = (
        UniqueConstraint(
            "student_id", "kind", "course", "semester", "grade", "code",
            name="uq_subject_student_scope_code",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False)

    kind: Mapped[str] = mapped_column(String(20), default="subject", server_default="subject")
    grade: Mapped[int | None] = mapped_column(Integer, nullable=True)

    course: Mapped[str | None] = mapped_column(String(100), nullable=True)
    semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(50))
    # For a book: the stored source PDF, so chapters can be shown as real pages
    # (diagrams, tables and layout intact) rather than as reflowed text.
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    topics: Mapped[list["SyllabusTopic"]] = relationship(back_populates="subject", order_by="SyllabusTopic.order")
