from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy import Column, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

# Which chapters a paper examines. Recorded at generation time so a strong score can
# mark exactly those chapters complete, the way a quiz completes its own topic.
question_paper_topic = Table(
    "question_paper_topic",
    Base.metadata,
    Column("paper_id", Integer, ForeignKey("question_paper.id", ondelete="CASCADE"), primary_key=True),
    Column("topic_id", Integer, ForeignKey("syllabus_topic.id", ondelete="CASCADE"), primary_key=True),
)


class QuestionPaper(Base):
    __tablename__ = "question_paper"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"), nullable=False, index=True)
    paper_type: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(255))
    total_marks: Mapped[float | None] = mapped_column(Float, nullable=True)

    # How long the paper allows. Null for papers imported from a PDF and for those
    # created before this was stored; the printed paper then derives one from the marks.
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    questions: Mapped[list["PastPaperQuestion"]] = relationship(
        back_populates="paper", order_by="PastPaperQuestion.order", cascade="all, delete-orphan"
    )
    topics: Mapped[list["SyllabusTopic"]] = relationship(secondary=question_paper_topic)
    submissions: Mapped[list["PaperSubmission"]] = relationship(
        back_populates="paper", cascade="all, delete-orphan"
    )


class PastPaperQuestion(Base):
    __tablename__ = "past_paper_question"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("question_paper.id"), nullable=False, index=True)
    number: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    section: Mapped[str | None] = mapped_column(String(100), nullable=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    # Answering this one needs a drawing, so a scanned answer sheet is expected.
    expects_diagram: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    # The model answer, and the credit-worthy points within it. Marking against a
    # reference is what makes a small local model able to grade at all: without one it
    # could not separate a correct answer from a wrong one. Null for papers imported
    # from a PDF, where no answer key exists.
    expected_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    marking_points: Mapped[str | None] = mapped_column(Text, nullable=True)

    paper: Mapped["QuestionPaper"] = relationship(back_populates="questions")
