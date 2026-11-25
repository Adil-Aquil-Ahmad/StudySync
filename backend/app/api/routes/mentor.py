from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.mentor import MentorConversation, MentorMessage
from app.models.student import Student
from app.schemas.mentor import MentorChatResponse, MentorMessageCreate, MentorMessagePublic
from app.services.context_builder import build_context
from app.services.math_service import solve_for_prompt
from app.services.llm_service import get_llm_service
from app.services.rag_service import build_rag_context, embed_pending_in_background, retrieve

router = APIRouter(prefix="/mentor", tags=["mentor"])


def _get_or_create_conversation(db: Session, student_id: int) -> MentorConversation:
    conversation = (
        db.query(MentorConversation)
        .filter(MentorConversation.student_id == student_id)
        .order_by(MentorConversation.created_at.desc())
        .first()
    )
    if conversation is None:
        conversation = MentorConversation(student_id=student_id)
        db.add(conversation)
        db.flush()
    return conversation


@router.get("/messages/me", response_model=MentorChatResponse)
def get_my_conversation(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> MentorChatResponse:
    conversation = _get_or_create_conversation(db, current.id)
    db.commit()
    return MentorChatResponse(
        conversation_id=conversation.id,
        messages=[MentorMessagePublic.model_validate(m) for m in conversation.messages],
    )


@router.post("/messages", response_model=MentorChatResponse, status_code=status.HTTP_201_CREATED)
def send_message(
    payload: MentorMessageCreate,
    background_tasks: BackgroundTasks,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> MentorChatResponse:
    # Ground the answer in the student's own material: retrieve the passages of their
    # books, Study Mode documents and past papers most relevant to the question, and
    # have the model cite them. Retrieval is an enhancement - if it fails for any
    # reason the mentor still answers from the memory context alone. Runs before the
    # conversation is touched because syncing the index commits, and a failed reply
    # must still roll back the student's message.
    rag_context = ""
    sources: list[dict] = []
    try:
        passages = retrieve(db, current.id, payload.content)
        rag_context, sources = build_rag_context(passages)
        background_tasks.add_task(embed_pending_in_background, current.id)
    except Exception:
        db.rollback()
        rag_context, sources = "", []

    conversation = _get_or_create_conversation(db, current.id)

    user_message = MentorMessage(conversation_id=conversation.id, role="user", content=payload.content)
    db.add(user_message)
    db.flush()

    system_prompt = build_context(db, current.id)
    if rag_context:
        system_prompt += "\n" + rag_context

    # Compute the maths rather than trusting the model's arithmetic. When nothing is
    # reliably computable this adds nothing, so the model answers as it would anyway.
    verified = solve_for_prompt(payload.content)
    if verified:
        system_prompt += "\n\n" + verified

    history = [{"role": m.role, "content": m.content} for m in conversation.messages]

    llm = get_llm_service()
    try:
        reply_text = llm.chat(history, system_prompt)
    except Exception as exc:
        # LLM providers raise SDK-specific errors (rate limits, invalid model, network
        # failures) in addition to our own RuntimeError for "not configured" - this is
        # the one place we degrade any of them into a clean 503 instead of a 500.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI mentor is temporarily unavailable: {exc}",
        ) from exc

    assistant_message = MentorMessage(
        conversation_id=conversation.id, role="assistant", content=reply_text, sources=sources or None
    )
    db.add(assistant_message)
    db.commit()
    db.refresh(conversation)

    return MentorChatResponse(
        conversation_id=conversation.id,
        messages=[MentorMessagePublic.model_validate(m) for m in conversation.messages],
    )
