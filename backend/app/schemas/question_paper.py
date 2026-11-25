from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

# Covers university exams and the school exam names used for grades 6-12.
PaperType = Literal["midterm", "endterm", "unit_test", "half_yearly", "annual", "practice"]

PAPER_TYPES: set[str] = {"midterm", "endterm", "unit_test", "half_yearly", "annual", "practice"}

# Tolerance when checking that a marking scheme adds up to the stated total.
MARKS_TOLERANCE = 0.01


class ParsedPaperQuestion(BaseModel):
    number: str
    text: str
    marks: float | None = None
    section: str | None = None
    # True when answering requires drawing or constructing a figure.
    expects_diagram: bool = False
    # The answer key. Generated papers carry one; papers imported from a PDF do not.
    expected_answer: str | None = None
    marking_points: str | None = None


class ParsedQuestionPaper(BaseModel):
    title: str
    total_marks: float | None = None
    duration_minutes: int | None = None
    questions: list[ParsedPaperQuestion]


class QuestionPaperConfirmRequest(BaseModel):
    subject_id: int
    paper_type: PaperType
    title: str = Field(min_length=1, max_length=255)
    total_marks: float | None = None
    duration_minutes: int | None = None
    questions: list[ParsedPaperQuestion]


class MarkingSchemeEntry(BaseModel):
    """"How many questions of this mark value", e.g. marks=3, count=6."""

    marks: float = Field(gt=0, le=100)
    count: int = Field(gt=0, le=100)

    @property
    def subtotal(self) -> float:
        return self.marks * self.count


class QuestionPaperBlueprint(BaseModel):
    """Generate a paper from a marking scheme instead of from past papers."""

    total_marks: float = Field(gt=0, le=1000)
    scheme: list[MarkingSchemeEntry] = Field(min_length=1)
    duration_minutes: int | None = Field(default=None, gt=0, le=600)
    topic_ids: list[int] | None = Field(
        default=None, description="Restrict the paper to these topics/chapters. Omit to use the whole subject."
    )
    instructions: str | None = Field(default=None, max_length=2000)

    @property
    def scheme_total(self) -> float:
        return sum(entry.subtotal for entry in self.scheme)

    @model_validator(mode="after")
    def check_scheme_adds_up(self) -> "QuestionPaperBlueprint":
        if abs(self.scheme_total - self.total_marks) > MARKS_TOLERANCE:
            breakdown = " + ".join(f"{e.count}x{e.marks:g}" for e in self.scheme)
            raise ValueError(
                f"Marking scheme adds up to {self.scheme_total:g} ({breakdown}), "
                f"but total marks is {self.total_marks:g}. Adjust the counts or the total."
            )
        return self


class QuestionPaperGenerateRequest(BaseModel):
    """With a blueprint, the paper is built to that marking scheme and no past papers
    are needed. Without one, it is modelled on previously uploaded past papers."""

    subject_id: int
    paper_type: PaperType
    # Chapters actually in this exam. Syllabi get trimmed, so a paper must be able to
    # cover only what was set. Omit to use every chapter in the subject.
    topic_ids: list[int] | None = None
    blueprint: QuestionPaperBlueprint | None = None


class QuestionPaperQuestionOut(BaseModel):
    id: int
    number: str
    text: str
    marks: float | None
    section: str | None
    expects_diagram: bool = False

    model_config = {"from_attributes": True}


class QuestionPaperSummary(BaseModel):
    id: int
    subject_id: int
    paper_type: str
    source: str
    title: str
    total_marks: float | None
    duration_minutes: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class QuestionPaperDetail(QuestionPaperSummary):
    questions: list[QuestionPaperQuestionOut]


class SubmissionImageOut(BaseModel):
    id: int
    original_filename: str | None
    content_type: str
    page_order: int

    model_config = {"from_attributes": True}


class PaperSubmissionOut(BaseModel):
    id: int
    paper_id: int
    created_at: datetime
    score_percent: float | None = None
    awarded_marks: float | None = None
    total_marks: float | None = None
    marked_by: str | None = None
    marked_at: datetime | None = None
    feedback: str | None = None
    images: list[SubmissionImageOut] = []
    marks: list["QuestionMarkOut"] = []

    model_config = {"from_attributes": True}


class QuestionMarkOut(BaseModel):
    question_id: int
    awarded_marks: float
    max_marks: float
    comment: str | None = None

    model_config = {"from_attributes": True}


class ManualMarkEntry(BaseModel):
    """One question's manual mark, keyed by the number printed on the paper."""

    number: str
    awarded_marks: float = Field(ge=0)
    comment: str | None = None


class ManualMarkRequest(BaseModel):
    # Manual marking is a parent's judgement, so it needs the parent code.
    unlock_code: str = Field(min_length=1, max_length=64)
    marks: list[ManualMarkEntry] = Field(min_length=1)
    feedback: str | None = None
