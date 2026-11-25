from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.student import Student
from app.models.syllabus_topic import SyllabusTopic
from app.models.video_check import VideoCheck
from app.schemas.youtube import (
    VideoCheckHistoryItem,
    VideoCheckRequest,
    VideoCheckResult,
    VideoSearchRequest,
    VideoSearchResponse,
)
from app.models.subject import Subject
from app.services.context_builder import build_context
from app.services.llm_service import get_llm_service
from app.services.topic_progress_service import mark_topic_in_progress_if_new
from app.models.enrollment import StudentEnrollment
from app.services.youtube_service import (
    build_search_query,
    classify_topic_query,
    classify_video,
    extract_video_id,
    fetch_video_metadata,
    search_videos,
)

router = APIRouter(prefix="/youtube", tags=["youtube"])


@router.post("/search", response_model=VideoSearchResponse)
def search_topic(
    payload: VideoSearchRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> VideoSearchResponse:
    query = payload.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be empty.")

    student_context = build_context(db, current.id)
    llm = get_llm_service()
    try:
        gate = classify_topic_query(llm, student_context, query)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Topic relevance check is temporarily unavailable: {exc}"
        ) from exc

    if not gate["relevant"]:
        return VideoSearchResponse(allowed=False, reasoning=gate["reasoning"], matched_subject=None, results=[])

    matched_subject = gate.get("matched_subject")

    # Prefer the real subject of the topic the student picked; fall back to whatever
    # subject the relevance gate matched the words against.
    subject_name = matched_subject
    topic: SyllabusTopic | None = None
    if payload.topic_id is not None:
        candidate = db.get(SyllabusTopic, payload.topic_id)
        if candidate is not None:
            owner = db.get(Subject, candidate.subject_id)
            if owner is not None and owner.student_id == current.id:
                topic = candidate
                subject_name = owner.name

    enrollment = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == current.id, StudentEnrollment.active.is_(True))
        .first()
    )

    refined_query = build_search_query(
        query,
        subject_name=subject_name,
        education_level=enrollment.education_level if enrollment else None,
        grade=enrollment.grade if enrollment else None,
        course=enrollment.course if enrollment else None,
    )

    try:
        raw_results = search_videos(refined_query)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not reach YouTube: {exc}") from exc

    if topic is not None:
        mark_topic_in_progress_if_new(db, current.id, topic.id)
        db.commit()

    return VideoSearchResponse(
        allowed=True,
        reasoning=gate["reasoning"],
        matched_subject=matched_subject,
        search_query=refined_query,
        results=raw_results,
    )


@router.post("/check", response_model=VideoCheckResult, status_code=status.HTTP_201_CREATED)
def check_video(
    payload: VideoCheckRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> VideoCheckResult:
    try:
        video_id = extract_video_id(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        metadata = fetch_video_metadata(video_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not reach YouTube: {exc}") from exc

    topic_hint = ""
    owned_topic: SyllabusTopic | None = None
    if payload.topic_id is not None:
        topic = db.get(SyllabusTopic, payload.topic_id)
        if topic is not None:
            topic_hint = f"\nThe student is specifically checking this against the topic: {topic.title}."
            subject = db.get(Subject, topic.subject_id)
            if subject is not None and subject.student_id == current.id:
                owned_topic = topic

    student_context = build_context(db, current.id)
    llm = get_llm_service()
    try:
        result = classify_video(llm, student_context, metadata, topic_hint)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Video classification is temporarily unavailable: {exc}"
        ) from exc

    video_check = VideoCheck(
        student_id=current.id,
        video_id=video_id,
        title=metadata["title"],
        channel_title=metadata["channel_title"],
        classification=result["classification"],
        reasoning=result["reasoning"],
        topic_id=payload.topic_id,
    )
    db.add(video_check)

    if owned_topic is not None and result["classification"] == "relevant":
        mark_topic_in_progress_if_new(db, current.id, owned_topic.id)

    db.commit()
    db.refresh(video_check)

    return VideoCheckResult(
        video_id=video_id,
        title=metadata["title"],
        channel_title=metadata["channel_title"],
        classification=result["classification"],
        reasoning=result["reasoning"],
    )


@router.get("/checks/me", response_model=list[VideoCheckHistoryItem])
def list_my_checks(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[VideoCheck]:
    return (
        db.query(VideoCheck)
        .filter(VideoCheck.student_id == current.id)
        .order_by(VideoCheck.created_at.desc())
        .limit(20)
        .all()
    )
