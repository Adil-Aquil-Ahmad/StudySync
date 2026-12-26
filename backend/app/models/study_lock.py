from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DailyStudyGoal(Base):
    """The parent-set requirement a student must meet before the desktop lock releases.
    One row per student; absent means the lock is not enforced for them."""

    __tablename__ = "daily_study_goal"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, unique=True, index=True)
    required_minutes: Mapped[int] = mapped_column(Integer, default=60)
    # Argon2 hash of the parent's unlock code - never stored in the clear.
    unlock_code_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # IANA zone, e.g. "Asia/Kolkata". The study "day" is local, not UTC.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")
    enforced: Mapped[bool] = mapped_column(Integer, default=1, server_default="1")
    # After the minutes, a short quiz on what was studied must be passed before the
    # lock releases, so time alone (a video left running) cannot open the machine.
    require_quiz: Mapped[bool] = mapped_column(Integer, default=1, server_default="1")
    quiz_pass_percent: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DailyStudyProgress(Base):
    """Credited study seconds for one student on one local calendar date.

    Kept as its own row per day so the lock can re-arm at local midnight without
    recomputing history, and so a completed day stays completed."""

    __tablename__ = "daily_study_progress"
    __table_args__ = (
        UniqueConstraint("student_id", "local_date", name="uq_daily_progress_student_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    local_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    credited_seconds: Mapped[int] = mapped_column(Integer, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quiz_passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Counts force-quits of the desktop lock, so a parent can see tampering.
    override_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
