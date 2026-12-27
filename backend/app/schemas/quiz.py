from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

QuestionType = Literal["mcq", "numerical", "short_answer"]
QuizType = Literal["topic_test", "mock", "revision", "daily_check"]


class QuestionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    text: str
    type: QuestionType
    options: list[str] | None
    difficulty: str


class QuizPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    type: QuizType
    questions: list[QuestionPublic]
    difficulty_band: str | None = None
    target_mix: dict[str, int] | None = None
    difficulty_reason: str | None = None
    # The end-of-day test cannot be handed in before this time.
    submit_opens_at: datetime | None = None


class QuizListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    type: QuizType


class AnswerSubmission(BaseModel):
    question_id: int
    answer: str
    time_taken_seconds: int | None = None


class AttemptSubmit(BaseModel):
    answers: list[AnswerSubmission]


class ResponseResult(BaseModel):
    question_id: int
    question_text: str
    student_answer: str
    is_correct: bool | None
    correct_answer: str | None = None
    awarded_fraction: float | None = None
    pending_review: bool = False


class TopicCompletionPrompt(BaseModel):
    topic_id: int
    title: str


class AttemptResult(BaseModel):
    attempt_id: int
    score: float
    max_score: int
    results: list[ResponseResult]
    eligible_for_completion: list[TopicCompletionPrompt] = []


class AttemptSummary(BaseModel):
    id: int
    quiz_id: int
    quiz_title: str
    score: float | None
    completed_at: datetime | None
