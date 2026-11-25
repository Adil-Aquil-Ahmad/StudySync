from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PaperSubmission(Base):
    """A student's answer sheet for one generated paper, with its marks once marked."""

    __tablename__ = "paper_submission"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("question_paper.id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Null until marked. "ai" or "manual" records how, because a parent's manual mark
    # should not be silently replaced by a later automatic one.
    score_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    awarded_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_marks: Mapped[float | None] = mapped_column(Float, nullable=True)
    marked_by: Mapped[str | None] = mapped_column(String(10), nullable=True)
    marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)

    paper: Mapped["QuestionPaper"] = relationship(back_populates="submissions")
    marks: Mapped[list["PaperQuestionMark"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan", order_by="PaperQuestionMark.id",
    )
    images: Mapped[list["PaperSubmissionImage"]] = relationship(
        back_populates="submission", order_by="PaperSubmissionImage.page_order",
        cascade="all, delete-orphan",
    )


class PaperSubmissionImage(Base):
    """One photographed or scanned page of an answer sheet."""

    __tablename__ = "paper_submission_image"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("paper_submission.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(500))
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str] = mapped_column(String(100))
    page_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    submission: Mapped["PaperSubmission"] = relationship(back_populates="images")


class PaperQuestionMark(Base):
    """Marks for one question of a submission, however they were awarded."""

    __tablename__ = "paper_question_mark"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("paper_submission.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(ForeignKey("past_paper_question.id"), nullable=False)
    awarded_marks: Mapped[float] = mapped_column(Float, default=0.0)
    max_marks: Mapped[float] = mapped_column(Float, default=0.0)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    submission: Mapped["PaperSubmission"] = relationship(back_populates="marks")
