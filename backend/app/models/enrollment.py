from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class StudentEnrollment(Base):
    __tablename__ = "student_enrollment"
    __table_args__ = (Index("ix_student_enrollment_student_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), nullable=False)

    # "university" students are described by course/year/semester; "school" students
    # (grades 6-12) are described by grade alone, so those three are nullable.
    education_level: Mapped[str] = mapped_column(String(20), default="university", server_default="university")
    grade: Mapped[int | None] = mapped_column(Integer, nullable=True)

    course: Mapped[str | None] = mapped_column(String(100), nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    academic_year: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    student: Mapped["Student"] = relationship(back_populates="enrollments")

    @property
    def label(self) -> str:
        """Human-readable description of what this student is studying."""
        if self.education_level == "school":
            return f"Class {self.grade}"
        return f"{self.course} - Year {self.year}, Semester {self.semester}"
