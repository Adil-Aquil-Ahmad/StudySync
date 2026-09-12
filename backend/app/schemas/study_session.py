from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StudySessionEventType = Literal["video", "quiz"]
StudySessionStatus = Literal["active", "ended"]


class StudySessionEventCreate(BaseModel):
    type: StudySessionEventType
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
    created_at: datetime


class StudySessionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    ended_at: datetime | None
    video_seconds: int
    quiz_seconds: int
    idle_seconds: int
    status: StudySessionStatus
    events: list[StudySessionEventPublic] = []
