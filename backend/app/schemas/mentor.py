from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["user", "assistant"]


class MentorMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Role
    content: str
    created_at: datetime


class MentorMessageCreate(BaseModel):
    content: str


class MentorChatResponse(BaseModel):
    conversation_id: int
    messages: list[MentorMessagePublic]
