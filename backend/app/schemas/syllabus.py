from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TopicStatus = Literal["not_started", "in_progress", "completed"]
GoalStatus = Literal["active", "completed"]


class TopicPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    order: int
    description: str | None
    module: str | None = None
    status: TopicStatus = "not_started"


class SubjectPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    topics: list[TopicPublic] = []


class SyllabusSummary(BaseModel):
    subjects: list[SubjectPublic]
    overall_completion_percent: float


class TopicProgressUpdate(BaseModel):
    status: TopicStatus


class GoalTopicSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str


class GoalCreate(BaseModel):
    description: str = Field(min_length=1)
    target_date: date
    topic_ids: list[int] = Field(min_length=1)


class GoalUpdate(BaseModel):
    status: GoalStatus


class GoalPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    description: str
    target_date: date
    status: GoalStatus
    topics: list[GoalTopicSummary] = []
