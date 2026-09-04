from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ActivityType = Literal["quiz_completed", "topic_completed", "mentor_question", "goal_updated"]


class ActivityItem(BaseModel):
    type: ActivityType
    title: str
    timestamp: datetime
