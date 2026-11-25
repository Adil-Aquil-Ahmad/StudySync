from datetime import date, datetime

from pydantic import BaseModel, Field

MIN_REQUIRED_MINUTES = 5
MAX_REQUIRED_MINUTES = 12 * 60


class StudyLockState(BaseModel):
    """Everything the desktop app needs to decide whether to hold the screen."""

    local_date: date
    enforced: bool
    required_seconds: int
    credited_seconds: int
    remaining_seconds: int
    completed: bool
    completed_at: datetime | None = None
    override_count: int = 0
    should_lock: bool


class StudyGoalUpdate(BaseModel):
    required_minutes: int = Field(ge=MIN_REQUIRED_MINUTES, le=MAX_REQUIRED_MINUTES)
    timezone: str = Field(default="UTC", max_length=64)
    enforced: bool = True
    # Set once by the parent; sent only when changing it.
    unlock_code: str | None = Field(default=None, min_length=4, max_length=64)


class StudyGoalPublic(BaseModel):
    required_minutes: int
    timezone: str
    enforced: bool
    has_unlock_code: bool


class UnlockRequest(BaseModel):
    unlock_code: str = Field(min_length=1, max_length=64)


class UnlockResult(BaseModel):
    unlocked: bool
    reason: str
