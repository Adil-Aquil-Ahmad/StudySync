from typing import Literal

from pydantic import BaseModel

TopicClassification = Literal["weak", "strong", "insufficient_data"]


class TopicAnalytics(BaseModel):
    topic_id: int
    topic_title: str
    subject_name: str
    answered_count: int
    correct_count: float
    accuracy_percent: float
    classification: TopicClassification


class AnalyticsSummary(BaseModel):
    topics: list[TopicAnalytics]
    weak_topics: list[TopicAnalytics]
    strong_topics: list[TopicAnalytics]
