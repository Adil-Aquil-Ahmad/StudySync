from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["user", "assistant"]


class MentorSource(BaseModel):
    """A passage of the student's own material that an answer was grounded in."""

    label: str
    source_type: str
    source_id: int
    title: str
    page: int | None = None
    snippet: str


class MentorMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Role
    content: str
    sources: list[MentorSource] | None = None
    created_at: datetime


class MentorMessageCreate(BaseModel):
    content: str


class MentorChatResponse(BaseModel):
    conversation_id: int
    messages: list[MentorMessagePublic]
