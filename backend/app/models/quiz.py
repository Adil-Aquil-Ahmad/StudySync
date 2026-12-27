from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Quiz(Base):
    __tablename__ = "quiz"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subject.id"), nullable=False)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(255))
    # Adaptive difficulty: the band chosen from the student's record, the target
    # easy/medium/hard counts, and the one-sentence reason shown to the student.
    difficulty_band: Mapped[str | None] = mapped_column(String(20), nullable=True)
    target_mix: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    difficulty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    questions: Mapped[list["Question"]] = relationship(back_populates="quiz", order_by="Question.id")

    @property
    def submit_opens_at(self) -> datetime | None:
        """The end-of-day test cannot be handed in until this time (UTC)."""
        from datetime import timedelta, timezone

        from app.services.study_credit_service import DAILY_QUIZ_TYPE, DAILY_TEST_MIN_SECONDS

        if self.type != DAILY_QUIZ_TYPE or self.created_at is None:
            return None
        created = self.created_at if self.created_at.tzinfo else self.created_at.replace(tzinfo=timezone.utc)
        return created + timedelta(seconds=DAILY_TEST_MIN_SECONDS)
