from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.core.config import data_dir
from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.book import (
    BookConfirmRequest,
    BookDetail,
    BookImportResult,
    BookSummary,
    ChapterDetail,
    ChapterPublic,
    ExtractedBook,
    ExtractedChapter,
)
from app.services.book_import_service import (
    delete_subject_and_contents,
    extract_book_structure,
    extract_chapter_content,
)
from app.services import pdf_text_service, rag_service
from app.services.llm_service import get_llm_service

router = APIRouter(prefix="/books", tags=["books"])

ALLOWED_MIME_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
BOOK_KIND = "book"

# Each chapter costs one model call of a few seconds to a minute. Extracting a whole
# textbook in one request would outlive any sensible HTTP timeout, so a request
# handles a bounded slice and the client comes back for the rest.
MAX_CHAPTERS_PER_REQUEST = 3

# The source PDF is kept so chapters can be shown as real pages. Text extraction is
# still stored, but it feeds the AI mentor rather than the reader.
BOOK_STORAGE_DIR = data_dir() / "books"


def _require_supported_file(file: UploadFile) -> None:
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF, PNG, JPEG, or WEBP files are supported.",
        )


def _owned_book(db: Session, book_id: int, student_id: int) -> Subject:
    book = db.get(Subject, book_id)
    if book is None or book.student_id != student_id or book.kind != BOOK_KIND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found")
    return book


def _chapter_public(topic: SyllabusTopic) -> ChapterPublic:
    return ChapterPublic(
        id=topic.id,
        number=topic.module,
        title=topic.title,
        order=topic.order,
        summary=topic.description,
        has_content=bool(topic.content),
        content_chars=len(topic.content or ""),
        start_page=topic.start_page,
        end_page=topic.end_page,
    )


def _book_detail(book: Subject) -> BookDetail:
    return BookDetail(
        id=book.id,
        name=book.name,
        code=book.code,
        grade=book.grade,
        chapter_count=len(book.topics),
        created_at=book.created_at,
        has_file=bool(book.file_path),
        page_count=book.page_count,
        chapters=[_chapter_public(t) for t in book.topics],
    )


@router.post("/preview", response_model=ExtractedBook)
async def preview_book(
    file: UploadFile,
    current: Student = Depends(get_current_student),
) -> ExtractedBook:
    """Read an uploaded book and return its chapter structure for review.

    A normal "digital" textbook already carries a text layer, so its chapters come
    straight out of the PDF - instantly, exactly, and without a model call. Only a
    scan with no text layer needs the model's vision extraction."""
    _require_supported_file(file)
    file_bytes = await file.read()

    if file.content_type == "application/pdf":
        try:
            parsed, _source = await run_in_threadpool(pdf_text_service.parse_book, file_bytes)
        except Exception:
            # No text layer, no detectable chapters, or an unreadable/corrupt file.
            # Fall back to the model rather than failing the upload.
            parsed = None
        if parsed:
            # Work out which book this is. A hardcoded code made every book share one
            # identity, so a second book's chapters were appended to the first.
            opening_pages = [chapter.content[:2000] for chapter in parsed[:2]]
            title, code, grade = pdf_text_service.book_identity(
                file.filename or "Untitled book", opening_pages
            )
            return ExtractedBook(
                book_title=title,
                subject_code=code,
                grade=grade,
                chapters=[
                    ExtractedChapter(
                        number=chapter.number,
                        title=chapter.title,
                        summary=" ".join(chapter.content.split())[:160] or None,
                    )
                    for chapter in parsed
                ],
            )

    llm = get_llm_service()
    try:
        return await run_in_threadpool(extract_book_structure, llm, file_bytes, file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Book extraction is temporarily unavailable: {exc}",
        ) from exc


@router.post("/confirm", response_model=BookImportResult, status_code=status.HTTP_201_CREATED)
def confirm_book(
    payload: BookConfirmRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> BookImportResult:
    """Save a reviewed book as a subject whose topics are its chapters."""
    book = (
        db.query(Subject)
        .filter(
            Subject.student_id == current.id,
            Subject.kind == BOOK_KIND,
            Subject.grade == payload.grade,
            Subject.code == payload.subject_code,
            # Matching the title too: re-uploading the same book updates it, while a
            # different book that happens to share a code stays separate.
            Subject.name == payload.book_title,
        )
        .first()
    )
    if book is None:
        book = Subject(
            student_id=current.id,
            kind=BOOK_KIND,
            grade=payload.grade,
            name=payload.book_title,
            code=payload.subject_code,
        )
        db.add(book)
        db.flush()

    last = (
        db.query(SyllabusTopic)
        .filter(SyllabusTopic.subject_id == book.id)
        .order_by(SyllabusTopic.order.desc())
        .first()
    )
    next_order = (last.order + 1) if last else 1

    created = 0
    for chapter in payload.chapters:
        db.add(
            SyllabusTopic(
                subject_id=book.id,
                title=chapter.title,
                order=next_order,
                description=chapter.summary or None,
                module=chapter.number,
                content=chapter.content or None,
            )
        )
        next_order += 1
        created += 1

    db.commit()
    return BookImportResult(book_id=book.id, chapters_created=created)


def _match_parsed_to_stored(stored: list, parsed: list) -> dict[int, object]:
    """Pair stored chapters with parsed ones by chapter number, then by title.

    Position is only used as a last resort when the two lists are the same length and
    nothing else matched - guessing by index across mismatched lists is how a chapter
    ends up showing another chapter's pages."""
    by_number = {str(c.number).strip(): c for c in parsed}
    by_title = {c.title.strip().lower(): c for c in parsed}

    matched: dict[int, object] = {}
    used: set[int] = set()
    for topic in stored:
        match = by_number.get(str(topic.module or "").strip())
        if match is None:
            match = by_title.get(topic.title.strip().lower())
        if match is not None:
            matched[topic.id] = match
            used.add(id(match))

    if not matched and len(stored) == len(parsed):
        for topic, chapter in zip(stored, parsed):
            matched[topic.id] = chapter
    return matched


@router.post("/{book_id}/extract-content", response_model=BookDetail)
async def extract_content(
    book_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    chapter_ids: str = Form("", description="Comma-separated chapter ids; empty means chapters still missing text"),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> BookDetail:
    """Fill in chapter text from the uploaded book.

    For a text-layer PDF every chapter is sliced out of the parsed page text in one
    pass - no model calls, no batching. Scans fall back to the model, a bounded few
    chapters per request, committing each as it lands."""
    book = _owned_book(db, book_id, current.id)
    _require_supported_file(file)

    wanted: set[int] | None = None
    if chapter_ids.strip():
        try:
            wanted = {int(part) for part in chapter_ids.split(",") if part.strip()}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="chapter_ids must be comma-separated integers") from exc

    if wanted is None:
        candidates = [t for t in book.topics if not t.content]
    else:
        candidates = [t for t in book.topics if t.id in wanted]
    if not candidates:
        return _book_detail(book)

    file_bytes = await file.read()

    # --- fast path: the PDF has a text layer ---
    if file.content_type == "application/pdf":
        try:
            parsed, _source = await run_in_threadpool(pdf_text_service.parse_book, file_bytes)
        except Exception:
            parsed = None  # fall back to the model for scans and unreadable files
        if parsed:
            # Keep the PDF itself: the reader shows real pages so diagrams, tables and
            # layout survive, while the extracted text backs the AI mentor.
            BOOK_STORAGE_DIR.mkdir(parents=True, exist_ok=True)
            stored_path = BOOK_STORAGE_DIR / f"book_{book.id}.pdf"
            stored_path.write_bytes(file_bytes)
            book.file_path = str(stored_path)

            matched = _match_parsed_to_stored(list(book.topics), parsed)
            # Page ranges apply to every chapter, not only the ones missing text.
            for topic in book.topics:
                match = matched.get(topic.id)
                if match is not None:
                    topic.start_page = match.start_page
                    topic.end_page = match.end_page
            book.page_count = max((c.end_page for c in parsed), default=0) + 1

            filled = 0
            for topic in candidates:
                match = matched.get(topic.id)
                if match is not None and match.content:
                    topic.content = match.content
                    filled += 1
            db.commit()
            _bank_book_exercises(db, current.id, book)
            rag_service.refresh_after_upload(db, current.id, background_tasks)
            db.refresh(book)
            return _book_detail(book)

    # --- fallback: a scan, so the model has to read the pages ---
    targets = candidates[:MAX_CHAPTERS_PER_REQUEST]
    llm = get_llm_service()
    failures: list[str] = []
    for topic in targets:
        try:
            text = await run_in_threadpool(
                extract_chapter_content,
                llm,
                file_bytes,
                file.content_type,
                ExtractedChapter(number=topic.module or str(topic.order), title=topic.title),
            )
        except Exception as exc:  # one bad chapter must not cost us the others
            failures.append(f"{topic.title}: {exc}")
            continue
        if text:
            topic.content = text
            db.commit()

    if failures and len(failures) == len(targets):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not extract any of these chapters. First error - {failures[0]}",
        )

    _bank_book_exercises(db, current.id, book)
    rag_service.refresh_after_upload(db, current.id, background_tasks)
    db.refresh(book)
    return _book_detail(book)


def _bank_book_exercises(db: Session, student_id: int, book: Subject) -> None:
    """File the book's printed exercise questions into its question bank, so quizzes
    have something to fall back on when no AI key works. Never fails the upload."""
    from app.services import question_bank_service

    try:
        question_bank_service.add_book_exercises(db, student_id, list(book.topics))
        db.commit()
    except Exception:
        db.rollback()


@router.get("", response_model=list[BookSummary])
def list_books(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[BookSummary]:
    books = (
        db.query(Subject)
        .options(selectinload(Subject.topics))
        .filter(Subject.student_id == current.id, Subject.kind == BOOK_KIND)
        .order_by(Subject.created_at.desc())
        .all()
    )
    return [
        BookSummary(
            id=b.id, name=b.name, code=b.code, grade=b.grade,
            chapter_count=len(b.topics), created_at=b.created_at,
            has_file=bool(b.file_path), page_count=b.page_count,
        )
        for b in books
    ]


@router.delete("/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(
    book_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> None:
    """Permanently delete a book, its chapters, and the quizzes, attempts and papers
    built from them."""
    book = _owned_book(db, book_id, current.id)
    delete_subject_and_contents(db, book)


@router.get("/{book_id}/file")
def get_book_file(
    book_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Stream the stored book PDF so the reader can render its real pages."""
    book = _owned_book(db, book_id, current.id)
    if not book.file_path or not Path(book.file_path).exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No PDF stored for this book yet. Re-upload it from the book page.",
        )
    return FileResponse(book.file_path, media_type="application/pdf", filename=f"{book.code}.pdf")


@router.get("/chapters/{chapter_id}", response_model=ChapterDetail)
def get_chapter(
    chapter_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> ChapterDetail:
    topic = db.get(SyllabusTopic, chapter_id)
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chapter not found")
    _owned_book(db, topic.subject_id, current.id)
    base = _chapter_public(topic)
    return ChapterDetail(**base.model_dump(), content=topic.content)


@router.get("/{book_id}", response_model=BookDetail)
def get_book(
    book_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> BookDetail:
    return _book_detail(_owned_book(db, book_id, current.id))
