from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EnrollmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course: str
    year: int
    semester: int
    academic_year: str
    active: bool


class StudentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    created_at: datetime
    enrollments: list[EnrollmentPublic] = []


class StudentUpdate(BaseModel):
    name: str | None = None
