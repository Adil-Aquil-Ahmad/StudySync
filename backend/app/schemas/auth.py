from typing import Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

EducationLevel = Literal["school", "university"]

MIN_GRADE = 6
MAX_GRADE = 12


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8)
    academic_year: str

    education_level: EducationLevel = "university"

    # school students (grades 6-12)
    grade: int | None = Field(default=None, ge=MIN_GRADE, le=MAX_GRADE)

    # university students
    course: str | None = None
    year: int | None = None
    semester: int | None = None

    @model_validator(mode="after")
    def check_level_fields(self) -> "SignupRequest":
        if self.education_level == "school":
            if self.grade is None:
                raise ValueError(f"grade is required for school students (must be {MIN_GRADE}-{MAX_GRADE})")
            self.course = None
            self.year = None
            self.semester = None
        else:
            missing = [f for f in ("course", "year", "semester") if getattr(self, f) is None]
            if missing:
                raise ValueError(f"{', '.join(missing)} required for university students")
            self.grade = None
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str
