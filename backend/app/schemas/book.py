from datetime import datetime

from pydantic import BaseModel, Field

MIN_GRADE = 6
MAX_GRADE = 12


class ExtractedChapter(BaseModel):
    number: str = Field(description='Chapter label as printed, e.g. "1", "3", "12"')
    title: str
    summary: str | None = None
    content: str | None = Field(default=None, description="Full text of the chapter")


class ExtractedBook(BaseModel):
    book_title: str
    subject_code: str
    grade: int | None = None
    chapters: list[ExtractedChapter]


class BookConfirmRequest(BaseModel):
    book_title: str = Field(min_length=1, max_length=255)
    subject_code: str = Field(min_length=1, max_length=50)
    grade: int = Field(ge=MIN_GRADE, le=MAX_GRADE)
    chapters: list[ExtractedChapter] = Field(min_length=1)


class ChapterPublic(BaseModel):
    id: int
    number: str | None
    title: str
    order: int
    summary: str | None
    has_content: bool
    content_chars: int
    # 0-based page range inside the book PDF, used to open the reader at this chapter.
    start_page: int | None = None
    end_page: int | None = None

    model_config = {"from_attributes": True}


class ChapterDetail(ChapterPublic):
    content: str | None


class BookSummary(BaseModel):
    id: int
    name: str
    code: str
    grade: int | None
    chapter_count: int
    created_at: datetime
    has_file: bool = False
    page_count: int | None = None

    model_config = {"from_attributes": True}


class BookDetail(BookSummary):
    chapters: list[ChapterPublic]


class BookImportResult(BaseModel):
    book_id: int
    chapters_created: int
