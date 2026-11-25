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


class VideoSearchRequest(BaseModel):
    query: str
    topic_id: int | None = None


class VideoSearchResultItem(BaseModel):
    video_id: str
    title: str
    channel_title: str
    thumbnail_url: str


class VideoSearchResponse(BaseModel):
    # The query actually sent to YouTube after adding subject/class context.
    # Returned for transparency and debugging; the UI keeps showing what was typed.
    allowed: bool
    reasoning: str
    matched_subject: str | None
    search_query: str | None = None
    results: list[VideoSearchResultItem]


class VideoCheckHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    video_id: str
    title: str
    classification: VideoClassification
    reasoning: str
    created_at: datetime
