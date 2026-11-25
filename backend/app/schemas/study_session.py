from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# pdf/book are reading, mentor is a tutoring exchange - all of them earn study credit.
StudySessionEventType = Literal["video", "quiz", "pdf", "book", "mentor", "paper"]
StudySessionStatus = Literal["active", "ended"]


class StudySessionEventCreate(BaseModel):
    type: StudySessionEventType
    # Which chapter this time was spent on, when the activity has one.
    topic_id: int | None = None
    # Which question paper was being solved, for 'paper' events.
    paper_id: int | None = None
    title: str = Field(min_length=1)
    reference_id: str | None = None
    score: float | None = None
    duration_seconds: int = Field(ge=0)


class StudySessionEventPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: StudySessionEventType
    title: str
    reference_id: str | None
    score: float | None
    duration_seconds: int
    topic_id: int | None = None
    paper_id: int | None = None
    # Resolved for display so the client needs no second lookup.
    topic_title: str | None = None
    subject_name: str | None = None
    paper_title: str | None = None
    paper_type: str | None = None
    # None for non-paper work. False means this time earns no credit yet.
    has_answer_copy: bool | None = None
    created_at: datetime


class StudySessionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    ended_at: datetime | None
    video_seconds: int
    quiz_seconds: int
    reading_seconds: int = 0
    mentor_seconds: int = 0
    paper_seconds: int = 0
    idle_seconds: int
    status: StudySessionStatus
    events: list[StudySessionEventPublic] = []
