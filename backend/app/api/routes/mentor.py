from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.mentor import MentorConversation, MentorMessage
from app.models.student import Student
from app.schemas.mentor import MentorChatResponse, MentorMessageCreate, MentorMessagePublic
from app.services.context_builder import build_context
from app.services.llm_service import get_llm_service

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
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> MentorChatResponse:
    conversation = _get_or_create_conversation(db, current.id)

    user_message = MentorMessage(conversation_id=conversation.id, role="user", content=payload.content)
    db.add(user_message)
    db.flush()

    system_prompt = build_context(db, current.id)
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

    assistant_message = MentorMessage(conversation_id=conversation.id, role="assistant", content=reply_text)
    db.add(assistant_message)
    db.commit()
    db.refresh(conversation)

    return MentorChatResponse(
        conversation_id=conversation.id,
        messages=[MentorMessagePublic.model_validate(m) for m in conversation.messages],
    )
