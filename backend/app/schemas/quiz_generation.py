from pydantic import BaseModel

from app.schemas.quiz import QuestionType


class QuizGenerateRequest(BaseModel):
    topic_id: int


class GeneratedQuestion(BaseModel):
    text: str
    type: QuestionType
    options: list[str] | None = None
    correct_answer: str
    tolerance: float | None = None
    difficulty: str = "medium"


class GeneratedQuiz(BaseModel):
    questions: list[GeneratedQuestion]
