from datetime import datetime
from typing import Literal

from pydantic import BaseModel

TopicClassification = Literal["weak", "strong", "insufficient_data"]

# A paper at or below this is treated as a weakness in the chapters it examined,
# mirroring the quiz threshold so one subject is not judged on two different bars.
PAPER_WEAK_THRESHOLD_PERCENT = 60.0


class TopicAnalytics(BaseModel):
    topic_id: int
    topic_title: str
    subject_name: str
    answered_count: int
    correct_count: float
    accuracy_percent: float
    classification: TopicClassification
    # Set when a marked question paper is what identified this chapter as weak.
    weak_from_paper: str | None = None


class RecentPaperScore(BaseModel):
    submission_id: int
    paper_id: int
    paper_title: str
    paper_type: str
    score_percent: float
    awarded_marks: float | None = None
    total_marks: float | None = None
    marked_by: str | None = None
    marked_at: datetime | None = None


class AnalyticsSummary(BaseModel):
    topics: list[TopicAnalytics]
    weak_topics: list[TopicAnalytics]
    strong_topics: list[TopicAnalytics]
    recent_papers: list[RecentPaperScore] = []
