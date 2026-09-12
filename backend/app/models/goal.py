from datetime import date, datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

academic_goal_topic = Table(
    "academic_goal_topic",
    Base.metadata,
    Column("goal_id", Integer, ForeignKey("academic_goal.id", ondelete="CASCADE"), primary_key=True),
    Column("topic_id", Integer, ForeignKey("syllabus_topic.id", ondelete="CASCADE"), primary_key=True),
)


class AcademicGoal(Base):
    __tablename__ = "academic_goal"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text)
    target_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    topics: Mapped[list["SyllabusTopic"]] = relationship(secondary=academic_goal_topic)
