from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BankQuestion(Base):
    """A ready-made question for one chapter, kept for when no AI key is working.

    Filled from the book's own exercises, from extra-question websites the student
    points at, or from pasted text or a file. Quizzes and papers are still written by
    the AI when it is available; these are the backup that keeps them working when
    every key has run out.
    """

    __tablename__ = "bank_question"
    __table_args__ = (UniqueConstraint("topic_id", "fingerprint", name="uq_bank_question_topic_text"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("syllabus_topic.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # book | web | text | file
    source: Mapped[str] = mapped_column(String(20))
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    section: Mapped[str | None] = mapped_column(String(120), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    # mcq | short_answer | long_answer | numerical
    type: Mapped[str] = mapped_column(String(20), default="short_answer")
    options: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # The answer from the source, when it gives one. Book exercises have none.
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Normalised text hash, so importing the same page twice adds nothing.
    fingerprint: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
