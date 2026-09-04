from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

VideoClassification = Literal["relevant", "possibly_relevant", "irrelevant"]


class VideoCheckRequest(BaseModel):
    url: str
    topic_id: int | None = None


class VideoCheckResult(BaseModel):
    video_id: str
    title: str
    channel_title: str
    classification: VideoClassification
    reasoning: str


class VideoCheckHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    video_id: str
    title: str
    classification: VideoClassification
    reasoning: str
    created_at: datetime
