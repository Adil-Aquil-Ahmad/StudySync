from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class StudySession(Base):
    __tablename__ = "study_session"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    video_seconds: Mapped[int] = mapped_column(Integer, default=0)
    quiz_seconds: Mapped[int] = mapped_column(Integer, default=0)
    reading_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    mentor_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    paper_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    idle_seconds: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")

    events: Mapped[list["StudySessionEvent"]] = relationship(
        back_populates="session", order_by="StudySessionEvent.created_at"
    )


class StudySessionEvent(Base):
    __tablename__ = "study_session_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("study_session.id"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(500))
    reference_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Which chapter/topic the time was spent on, so a parent can see where a
    # child is stuck rather than only how long they studied.
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("syllabus_topic.id"), nullable=True, index=True)
    # Which question paper was being solved, so the time can be reported against it
    # and checked for a matching answer copy.
    paper_id: Mapped[int | None] = mapped_column(ForeignKey("question_paper.id"), nullable=True, index=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["StudySession"] = relationship(back_populates="events")
    topic: Mapped["SyllabusTopic | None"] = relationship()
    paper: Mapped["QuestionPaper | None"] = relationship()

    @property
    def topic_title(self) -> str | None:
        """Chapter name, resolved for display so a parent can see where the time went."""
        return self.topic.title if self.topic is not None else None

    @property
    def subject_name(self) -> str | None:
        return self.topic.subject.name if self.topic is not None and self.topic.subject else None

    @property
    def paper_title(self) -> str | None:
        return self.paper.title if self.paper is not None else None

    @property
    def paper_type(self) -> str | None:
        return self.paper.paper_type if self.paper is not None else None

    @property
    def has_answer_copy(self) -> bool | None:
        """None when this is not paper work. False means the time only half counts."""
        if self.paper is None:
            return None
        return len(self.paper.submissions) > 0
