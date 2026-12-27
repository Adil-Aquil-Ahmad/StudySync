from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EnrollmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    education_level: str
    # School students (grades 6-12) have a grade and no course/year/semester;
    # university students have the reverse. Both shapes must serialise.
    grade: int | None = None
    course: str | None = None
    year: int | None = None
    semester: int | None = None
    academic_year: str
    active: bool
    label: str


class StudentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    created_at: datetime
    enrollments: list[EnrollmentPublic] = []


class ClassChange(BaseModel):
    """Move to another class (school) or year/semester (university)."""

    grade: int | None = Field(default=None, ge=1, le=12)
    year: int | None = Field(default=None, ge=1, le=8)
    semester: int | None = Field(default=None, ge=1, le=16)
    academic_year: str | None = Field(default=None, max_length=20)


class StudentUpdate(BaseModel):
    name: str | None = None
