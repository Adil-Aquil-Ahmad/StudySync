import re
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, selectinload

from app.core.config import data_dir
from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.paper_submission import PaperSubmission, PaperSubmissionImage
from app.models.question_paper import PastPaperQuestion, QuestionPaper
from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.question_paper import (
    PAPER_TYPES,
    ParsedQuestionPaper,
    QuestionPaperConfirmRequest,
    QuestionPaperDetail,
    QuestionPaperGenerateRequest,
    QuestionPaperSummary,
    PaperSubmissionOut,
    ManualMarkRequest,
)
from app.core.security import verify_password
from app.models.study_lock import DailyStudyGoal
from app.services.llm_service import get_llm_service
from app.services.paper_marking_service import (
    apply_marks,
    mark_with_ai,
    transcribe_pages,
)
from app.services.paper_pdf_service import build_paper_pdf
from app.services import rag_service
from app.services.audience import describe_audience
from app.services.question_paper_service import (
    extract_question_paper_from_file,
    generate_paper_from_blueprint,
    generate_paper_from_pattern,
)

router = APIRouter(prefix="/question-papers", tags=["question-papers"])

ALLOWED_MIME_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}

# Answer sheets are photographed, so images only - a PDF here is almost always a
# mis-click, and accepting it would silently store something unviewable.
SUBMISSION_MIME_TYPES = {"image/png", "image/jpeg", "image/webp", "image/heic"}
SUBMISSION_STORAGE_DIR = data_dir() / "submissions"
MAX_SUBMISSION_PAGES = 20


def _owned_subject(db: Session, subject_id: int, student_id: int) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None or subject.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    return subject


def _save_paper(
    db: Session,
    subject_id: int,
    paper_type: str,
    source: str,
    parsed: ParsedQuestionPaper,
    topics=None,
) -> QuestionPaper:
    paper = QuestionPaper(
        subject_id=subject_id,
        paper_type=paper_type,
        source=source,
        title=parsed.title,
        total_marks=parsed.total_marks,
        duration_minutes=parsed.duration_minutes,
    )
    db.add(paper)
    db.flush()

    # Remember the chapters examined, so a strong score can complete exactly those.
    if topics:
        paper.topics = list(topics)

    for order, q in enumerate(parsed.questions, start=1):
        db.add(
            PastPaperQuestion(
                paper_id=paper.id,
                number=q.number,
                text=q.text,
                marks=q.marks,
                section=q.section,
                expects_diagram=q.expects_diagram,
                expected_answer=q.expected_answer,
                marking_points=q.marking_points,
                order=order,
            )
        )
    db.commit()

    return (
        db.query(QuestionPaper)
        .options(selectinload(QuestionPaper.questions))
        .filter(QuestionPaper.id == paper.id)
        .first()
    )


@router.post("/parse", response_model=ParsedQuestionPaper)
async def parse_paper(
    file: UploadFile,
    subject_id: int = Form(...),
    paper_type: str = Form(...),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> ParsedQuestionPaper:
    if paper_type not in PAPER_TYPES:
        raise HTTPException(
            status_code=422, detail=f"paper_type must be one of: {', '.join(sorted(PAPER_TYPES))}."
        )
    _owned_subject(db, subject_id, current.id)
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF, PNG, JPEG, or WEBP files are supported.",
        )

    file_bytes = await file.read()
    llm = get_llm_service()
    try:
        return await run_in_threadpool(
            extract_question_paper_from_file, llm, file_bytes, file.content_type, paper_type
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Question paper extraction is temporarily unavailable: {exc}",
        ) from exc


@router.post("/confirm", response_model=QuestionPaperDetail, status_code=status.HTTP_201_CREATED)
def confirm_paper(
    payload: QuestionPaperConfirmRequest,
    background_tasks: BackgroundTasks,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> QuestionPaper:
    from app.services import rag_service

    _owned_subject(db, payload.subject_id, current.id)
    parsed = ParsedQuestionPaper(title=payload.title, total_marks=payload.total_marks, questions=payload.questions)
    paper = _save_paper(db, payload.subject_id, payload.paper_type, "past", parsed)
    rag_service.refresh_after_upload(db, current.id, background_tasks)
    return paper


@router.get("", response_model=list[QuestionPaperSummary])
def list_papers(
    subject_id: int,
    paper_type: str | None = None,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[QuestionPaper]:
    _owned_subject(db, subject_id, current.id)
    query = db.query(QuestionPaper).filter(QuestionPaper.subject_id == subject_id)
    if paper_type is not None:
        query = query.filter(QuestionPaper.paper_type == paper_type)
    return query.order_by(QuestionPaper.created_at.desc()).all()


@router.post("/generate", response_model=QuestionPaperDetail, status_code=status.HTTP_201_CREATED)
def generate_paper(
    payload: QuestionPaperGenerateRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> QuestionPaper:
    subject = _owned_subject(db, payload.subject_id, current.id)
    llm = get_llm_service()

    # Resolve the chapters in scope once: a request-level selection wins, then the
    # blueprint's, then the whole subject.
    selected_ids = payload.topic_ids or (payload.blueprint.topic_ids if payload.blueprint else None)
    selected_topics = list(subject.topics)
    if selected_ids:
        wanted = set(selected_ids)
        selected_topics = [t for t in subject.topics if t.id in wanted]
        if not selected_topics:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="None of the selected chapters belong to this subject.",
            )
    if not selected_topics:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Add at least one chapter to this subject before generating a paper.",
        )

    audience = describe_audience(db, current.id, subject)
    # Each chapter's own text, or the student's uploaded material on it, so the paper is
    # written from what they actually study rather than from the chapter title alone.
    materials = {t.id: rag_service.material_for_topic(db, current.id, t, budget=4000) for t in selected_topics}

    if payload.blueprint is not None:
        # Build to the given marking scheme - no past papers required.
        blueprint = payload.blueprint
        try:
            parsed = generate_paper_from_blueprint(
                llm, subject, payload.paper_type, blueprint, selected_topics, audience=audience, materials=materials
            )
        except Exception as exc:
            parsed = _backup_paper(
                db, subject, payload.paper_type, selected_topics, materials, exc,
                scheme=[(entry.marks, entry.count) for entry in blueprint.scheme],
                total_marks=blueprint.total_marks,
            )
        # The student stated the duration in the blueprint, so it is authoritative.
        if blueprint.duration_minutes:
            parsed.duration_minutes = blueprint.duration_minutes
        return _save_paper(db, subject.id, payload.paper_type, "generated", parsed, selected_topics)

    # Otherwise model the paper on previously uploaded past papers.
    past_papers = (
        db.query(QuestionPaper)
        .options(selectinload(QuestionPaper.questions))
        .filter(
            QuestionPaper.subject_id == payload.subject_id,
            QuestionPaper.paper_type == payload.paper_type,
            QuestionPaper.source == "past",
        )
        .order_by(QuestionPaper.created_at.desc())
        .limit(5)
        .all()
    )
    if not past_papers:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"No past {payload.paper_type} papers for this subject. Upload one, "
                "or supply a marking scheme to generate without past papers."
            ),
        )

    try:
        parsed = generate_paper_from_pattern(
            llm, subject, payload.paper_type, past_papers, selected_topics, audience=audience, materials=materials
        )
    except Exception as exc:
        totals = [p.total_marks for p in past_papers if p.total_marks]
        parsed = _backup_paper(
            db, subject, payload.paper_type, selected_topics, materials, exc,
            total_marks=round(sum(totals) / len(totals)) if totals else None,
        )

    return _save_paper(db, subject.id, payload.paper_type, "generated", parsed, selected_topics)


def _backup_paper(db, subject, paper_type, topics, materials, ai_error, scheme=None, total_marks=None):
    """No working AI key: build the paper from the chapters' question banks."""
    from app.services import question_bank_service
    from app.services.question_paper_service import PAPER_TYPE_LABELS

    try:
        return question_bank_service.backup_paper(
            db, topics, f"{PAPER_TYPE_LABELS.get(paper_type, 'Practice')} - {subject.name}",
            scheme=scheme, total_marks=total_marks, materials=materials,
        )
    except ValueError as backup_error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Paper generation is temporarily unavailable: {ai_error}. {backup_error}",
        ) from ai_error


@router.get("/{paper_id}", response_model=QuestionPaperDetail)
def get_paper(
    paper_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> QuestionPaper:
    paper = (
        db.query(QuestionPaper)
        .options(selectinload(QuestionPaper.questions))
        .filter(QuestionPaper.id == paper_id)
        .first()
    )
    if paper is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question paper not found")
    _owned_subject(db, paper.subject_id, current.id)
    return paper


@router.get("/{paper_id}/pdf")
def download_paper_pdf(
    paper_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Response:
    """Download the paper as a printable PDF."""
    paper = (
        db.query(QuestionPaper)
        .options(selectinload(QuestionPaper.questions))
        .filter(QuestionPaper.id == paper_id)
        .first()
    )
    if paper is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question paper not found")
    subject = _owned_subject(db, paper.subject_id, current.id)

    pdf = build_paper_pdf(paper, subject.name)

    # A filename the student can find again among their downloads.
    safe_title = re.sub(r"[^A-Za-z0-9]+", "-", paper.title).strip("-") or "question-paper"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.pdf"'},
    )


def _owned_paper(db: Session, paper_id: int, student_id: int) -> QuestionPaper:
    paper = db.get(QuestionPaper, paper_id)
    if paper is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question paper not found")
    _owned_subject(db, paper.subject_id, student_id)
    return paper


@router.post(
    "/{paper_id}/submissions",
    response_model=PaperSubmissionOut,
    status_code=status.HTTP_201_CREATED,
)
async def submit_answers(
    paper_id: int,
    files: list[UploadFile] = File(..., description="Photographs of the solved answer sheet"),
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> PaperSubmission:
    """Store photographs of a solved paper.

    Grading is deliberately not implemented: the images are saved so they are not lost,
    and an evaluation step can read them later without the student resubmitting.
    """
    paper = _owned_paper(db, paper_id, current.id)

    if not files:
        raise HTTPException(status_code=422, detail="Attach at least one photo of your answers.")
    if len(files) > MAX_SUBMISSION_PAGES:
        raise HTTPException(
            status_code=422,
            detail=f"Attach at most {MAX_SUBMISSION_PAGES} pages in one submission.",
        )
    for upload in files:
        if upload.content_type not in SUBMISSION_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Answer sheets must be photos (PNG, JPEG, WEBP or HEIC).",
            )

    submission = PaperSubmission(paper_id=paper.id, student_id=current.id)
    db.add(submission)
    db.flush()

    directory = SUBMISSION_STORAGE_DIR / f"submission_{submission.id}"
    directory.mkdir(parents=True, exist_ok=True)

    saved_pages = 0
    for order, upload in enumerate(files, start=1):
        suffix = Path(upload.filename or "page").suffix or ".jpg"
        destination = directory / f"page_{order}{suffix}"
        destination.write_bytes(await upload.read())
        db.add(
            PaperSubmissionImage(
                submission_id=submission.id,
                file_path=str(destination),
                original_filename=upload.filename,
                content_type=upload.content_type,
                page_order=order,
            )
        )
        saved_pages += 1

    # Never leave an empty submission behind: it would look like a real attempt and
    # would wrongly satisfy the "answers were submitted" credit rule. Counted locally
    # because the relationship is not loaded until after the commit.
    if saved_pages == 0:
        db.rollback()
        raise HTTPException(status_code=422, detail="None of those files could be saved.")

    db.commit()
    db.refresh(submission)
    return submission


@router.get("/{paper_id}/submissions", response_model=list[PaperSubmissionOut])
def list_submissions(
    paper_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[PaperSubmission]:
    _owned_paper(db, paper_id, current.id)
    return (
        db.query(PaperSubmission)
        .options(selectinload(PaperSubmission.images), selectinload(PaperSubmission.marks))
        .filter(PaperSubmission.paper_id == paper_id, PaperSubmission.student_id == current.id)
        # id breaks the tie: two submissions in the same second would otherwise
        # come back in an arbitrary order.
        .order_by(PaperSubmission.created_at.desc(), PaperSubmission.id.desc())
        .all()
    )


@router.get("/submissions/images/{image_id}")
def get_submission_image(
    image_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> FileResponse:
    image = db.get(PaperSubmissionImage, image_id)
    if image is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")

    submission = db.get(PaperSubmission, image.submission_id)
    if submission is None or submission.student_id != current.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    if not Path(image.file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That image is no longer stored.")

    return FileResponse(image.file_path, media_type=image.content_type)


def _owned_submission(db: Session, submission_id: int, student_id: int) -> PaperSubmission:
    submission = db.get(PaperSubmission, submission_id)
    if submission is None or submission.student_id != student_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found")
    return submission


def _require_parent_code(db: Session, student_id: int, code: str) -> None:
    """Manual marking is a parent's judgement, so it is gated the same way the study
    lock is. With no code configured the gate cannot be enforced, so it is open."""
    goal = db.query(DailyStudyGoal).filter(DailyStudyGoal.student_id == student_id).first()
    if goal is None or not goal.unlock_code_hash:
        return
    if not verify_password(code, goal.unlock_code_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect parent code.")


@router.delete("/submissions/{submission_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_submission(
    submission_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> None:
    """Delete an attempt and its photos."""
    submission = _owned_submission(db, submission_id, current.id)
    paths = [Path(image.file_path) for image in submission.images]

    db.delete(submission)
    db.commit()

    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # the row is gone; a stray file is not worth failing the request


@router.post("/submissions/{submission_id}/mark-ai", response_model=PaperSubmissionOut)
async def mark_submission_with_ai(
    submission_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> PaperSubmission:
    """Read the photographed answers and mark them against the paper."""
    submission = _owned_submission(db, submission_id, current.id)
    paper = _owned_paper(db, submission.paper_id, current.id)

    if not submission.images:
        raise HTTPException(status_code=422, detail="This attempt has no pages to mark.")
    if not paper.questions:
        raise HTTPException(status_code=422, detail="This paper has no questions to mark against.")

    pages: list[tuple[bytes, str]] = []
    for image in submission.images:
        path = Path(image.file_path)
        if path.exists():
            pages.append((path.read_bytes(), image.content_type))
    if not pages:
        raise HTTPException(status_code=422, detail="The photos for this attempt are no longer stored.")

    llm = get_llm_service()
    try:
        transcription = await run_in_threadpool(transcribe_pages, llm, pages)

        # Refuse to mark a bad read. A wrong score on a child's work is worse than no
        # score, and a high one would wrongly complete chapters too.
        if not transcription.is_reliable:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"{transcription.problem} Retake the photos in better light, "
                    "or mark this attempt manually."
                ),
            )

        result = await run_in_threadpool(mark_with_ai, llm, paper, transcription.text)
    except HTTPException:
        raise  # an unreliable read is a 422, not a service failure
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Marking is temporarily unavailable: {exc}",
        ) from exc

    awarded = {str(m.get("number")): float(m.get("awarded_marks", 0) or 0) for m in result.get("marks", [])}
    comments = {str(m.get("number")): m.get("comment") for m in result.get("marks", [])}
    # A vision-sourced read may be marked, but must not silently retire chapters: a
    # local vision model was measured fabricating numbers that are not on the page.
    return apply_marks(
        db, submission, paper, awarded, comments, "ai", result.get("feedback"),
        may_complete_chapters=transcription.may_complete_chapters,
    )


@router.post("/submissions/{submission_id}/mark-manual", response_model=PaperSubmissionOut)
def mark_submission_manually(
    submission_id: int,
    payload: ManualMarkRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> PaperSubmission:
    """Mark question by question. Requires the parent code."""
    submission = _owned_submission(db, submission_id, current.id)
    paper = _owned_paper(db, submission.paper_id, current.id)
    _require_parent_code(db, current.id, payload.unlock_code)

    awarded = {entry.number: entry.awarded_marks for entry in payload.marks}
    comments = {entry.number: entry.comment for entry in payload.marks if entry.comment}
    return apply_marks(db, submission, paper, awarded, comments, "manual", payload.feedback)
