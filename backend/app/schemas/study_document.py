from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StudyDocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    mime_type: str
    page_count: int
    created_at: datetime


class ExplainMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ExplainRequest(BaseModel):
    page_number: int = Field(ge=1)
    selected_text: str = Field(min_length=1)
    question: str | None = None
    conversation: list[ExplainMessage] = []


class ExplainResponse(BaseModel):
    answer: str
    prompt_used: str
