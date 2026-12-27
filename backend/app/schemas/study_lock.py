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
    # "study" -> "quiz" -> "done"
    phase: str = "study"
    quiz_required: bool = False
    quiz_passed: bool = False
    quiz_pass_percent: int = 60
    # Every day needs time on a chapter never studied before; revision counts half.
    new_topic_seconds: int = 0
    new_topic_required_seconds: int = 0
    revision_seconds: int = 0
    # Per-day ceilings, e.g. {"mentor": {"used": 300, "cap": 900}}.
    daily_caps: dict[str, dict[str, int]] = {}
    # The end-of-day test cannot be handed in sooner than this after it is set.
    test_min_seconds: int = 0
    should_lock: bool


class StudyGoalUpdate(BaseModel):
    required_minutes: int = Field(ge=MIN_REQUIRED_MINUTES, le=MAX_REQUIRED_MINUTES)
    timezone: str = Field(default="UTC", max_length=64)
    enforced: bool = True
    require_quiz: bool = True
    quiz_pass_percent: int = Field(default=60, ge=10, le=100)
    # Set once by the parent; sent only when changing it.
    unlock_code: str | None = Field(default=None, min_length=4, max_length=64)
    # Once a code exists, every change must carry it - otherwise the student could
    # simply switch the lock off.
    current_unlock_code: str | None = Field(default=None, max_length=64)


class StudyGoalPublic(BaseModel):
    required_minutes: int
    timezone: str
    enforced: bool
    has_unlock_code: bool
    require_quiz: bool = True
    quiz_pass_percent: int = 60


class DailyQuizCreated(BaseModel):
    quiz_id: int
    topics: list[str]


class UnlockRequest(BaseModel):
    unlock_code: str = Field(min_length=1, max_length=64)


class UnlockResult(BaseModel):
    unlocked: bool
    reason: str
