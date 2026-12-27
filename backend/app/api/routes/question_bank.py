"""A book's question bank: backup questions for when no AI key works."""
from collections import Counter

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.api.routes.books import _owned_book
from app.core.database import get_db
from app.models.bank_question import BankQuestion
from app.models.student import Student
from app.services import pdf_text_service
from app.services import question_bank_service as bank

router = APIRouter(prefix="/books", tags=["question bank"])

MAX_FILE_BYTES = 30 * 1024 * 1024


class ChapterBank(BaseModel):
    topic_id: int
    title: str
    total: int
    with_answers: int
    from_book: int
    from_web: int
    from_text: int


class BankSummary(BaseModel):
    total: int
    chapters: list[ChapterBank]


class BankQuestionOut(BaseModel):
    id: int
    topic_id: int
    source: str
    source_url: str | None
    section: str | None
    text: str
    type: str
    options: list[str] | None
    answer: str | None
    marks: float | None

    model_config = {"from_attributes": True}


class UrlImport(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    topic_id: int | None = None


class TextImport(BaseModel):
    text: str = Field(min_length=10, max_length=500_000)
    topic_id: int | None = None


class ImportResult(BaseModel):
    topic_id: int
    chapter: str
    found: int
    added: int
    url: str | None = None
    error: str | None = None


def _summary(db: Session, book) -> BankSummary:
    rows = db.query(BankQuestion).filter(BankQuestion.topic_id.in_([t.id for t in book.topics])).all()
    by_topic: dict[int, list[BankQuestion]] = {}
    for row in rows:
        by_topic.setdefault(row.topic_id, []).append(row)
    chapters = []
    for topic in sorted(book.topics, key=lambda t: t.order):
        items = by_topic.get(topic.id, [])
        sources = Counter(q.source for q in items)
        chapters.append(
            ChapterBank(
                topic_id=topic.id, title=topic.title, total=len(items),
                with_answers=sum(1 for q in items if q.answer),
                from_book=sources["book"], from_web=sources["web"], from_text=sources["text"] + sources["file"],
            )
        )
    return BankSummary(total=len(rows), chapters=chapters)


def _topic_in_book(book, topic_id: int | None):
    if topic_id is None:
        return None
    for topic in book.topics:
        if topic.id == topic_id:
            return topic
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That chapter is not in this book.")


def _import_text(db: Session, student_id: int, book, text: str, topic_id: int | None, source: str) -> list[ImportResult]:
    topic = _topic_in_book(book, topic_id)
    if topic is not None:
        items = bank.parse_qa_text(text)
        added = bank.save_items(db, student_id, topic.id, items, source)
        return [ImportResult(topic_id=topic.id, chapter=topic.title, found=len(items), added=added)]

    pieces = bank.split_by_chapters(text, list(book.topics))
    if not pieces:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Could not tell which chapter these questions belong to. Pick the chapter and try again.",
        )
    by_id = {t.id: t for t in book.topics}
    results = []
    for chapter_id, piece in pieces.items():
        items = bank.parse_qa_text(piece)
        added = bank.save_items(db, student_id, chapter_id, items, source)
        results.append(ImportResult(topic_id=chapter_id, chapter=by_id[chapter_id].title, found=len(items), added=added))
    return results


@router.get("/{book_id}/question-bank", response_model=BankSummary)
def get_bank(book_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)) -> BankSummary:
    return _summary(db, _owned_book(db, book_id, current.id))


@router.get("/{book_id}/question-bank/chapters/{topic_id}", response_model=list[BankQuestionOut])
def list_chapter_questions(
    book_id: int, topic_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[BankQuestion]:
    book = _owned_book(db, book_id, current.id)
    _topic_in_book(book, topic_id)
    return db.query(BankQuestion).filter(BankQuestion.topic_id == topic_id).order_by(BankQuestion.id).all()


@router.post("/{book_id}/question-bank/url", response_model=list[ImportResult])
def import_url(
    payload: UrlImport, book_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[ImportResult]:
    """A chapter page of an extra-questions site, or a subject page listing every chapter."""
    book = _owned_book(db, book_id, current.id)
    _topic_in_book(book, payload.topic_id)
    try:
        results = bank.import_from_url(db, current.id, list(book.topics), payload.url.strip(), payload.topic_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    db.commit()
    return [ImportResult(**r) for r in results]


@router.post("/{book_id}/question-bank/text", response_model=list[ImportResult])
def import_text(
    payload: TextImport, book_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[ImportResult]:
    """Questions copied from a website or typed in, laid out as "Question 1. ... Answer: ..."."""
    book = _owned_book(db, book_id, current.id)
    results = _import_text(db, current.id, book, payload.text, payload.topic_id, "text")
    db.commit()
    return results


@router.post("/{book_id}/question-bank/file", response_model=list[ImportResult])
async def import_file(
    book_id: int,
    file: UploadFile = File(...),
    topic_id: int | None = Form(None),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[ImportResult]:
    """A question bank as a PDF (typed or scanned), a saved web page, or a text file."""
    book = _owned_book(db, book_id, current.id)
    data = await file.read()
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="That file is over 30 MB.")
    name = (file.filename or "").lower()
    if file.content_type == "application/pdf" or name.endswith(".pdf"):
        from starlette.concurrency import run_in_threadpool

        def pdf_text() -> str:
            doc = pdf_text_service.open_document(data)
            try:
                pages = pdf_text_service.extract_pages(doc)
                if not pdf_text_service.has_text_layer(pages):
                    pages = pdf_text_service.ocr_pages(doc, data)
                return "\n".join(pages)
            finally:
                doc.close()

        text = await run_in_threadpool(pdf_text)
    elif name.endswith((".html", ".htm")) or (file.content_type or "").startswith("text/html"):
        text = bank.page_from_html(data.decode("utf-8", errors="replace")).text
    elif name.endswith(".txt") or (file.content_type or "").startswith("text/"):
        text = data.decode("utf-8", errors="replace")
    else:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Use a PDF, a saved web page or a .txt file.")
    if not text.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No readable text found in that file.")
    results = _import_text(db, current.id, book, text, topic_id, "file")
    db.commit()
    return results


@router.post("/{book_id}/question-bank/from-book", response_model=BankSummary)
def add_from_book(book_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)) -> BankSummary:
    """Read the exercise questions printed in the book into its bank (again)."""
    book = _owned_book(db, book_id, current.id)
    bank.add_book_exercises(db, current.id, list(book.topics))
    db.commit()
    return _summary(db, book)


@router.delete("/{book_id}/question-bank/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(
    book_id: int, question_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> None:
    book = _owned_book(db, book_id, current.id)
    question = db.get(BankQuestion, question_id)
    if question is None or question.topic_id not in {t.id for t in book.topics}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found")
    db.delete(question)
    db.commit()


@router.delete("/{book_id}/question-bank/chapters/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def clear_chapter(
    book_id: int, topic_id: int, current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> None:
    book = _owned_book(db, book_id, current.id)
    _topic_in_book(book, topic_id)
    db.query(BankQuestion).filter(BankQuestion.topic_id == topic_id).delete()
    db.commit()
