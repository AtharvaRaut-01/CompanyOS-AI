import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models import Conversation, Message, User
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationHistory,
    ConversationSummary,
)
from app.services.llm_service import (
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    generate_response,
)


logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


def _database_unavailable(error: SQLAlchemyError) -> HTTPException:
    logger.exception("Database operation failed while processing chat")
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Chat history is currently unavailable.",
    )


def _get_owned_conversation(
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
    session: Session,
) -> Conversation:
    try:
        conversation = session.scalar(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )
    except SQLAlchemyError as error:
        raise _database_unavailable(error) from error

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conversation


def _conversation_title(message: str) -> str:
    normalized = " ".join(message.split())
    return normalized if len(normalized) <= 255 else f"{normalized[:252].rstrip()}..."


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ChatResponse:
    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    conversation = (
        _get_owned_conversation(request.conversation_id, user.id, session)
        if request.conversation_id is not None
        else None
    )

    try:
        ai_response = generate_response(request.message)
    except LLMRateLimitError as error:
        logger.warning("Gemini rate limit reached")
        raise HTTPException(
            status_code=429,
            detail="The AI service is rate limited. Please try again later.",
        ) from error
    except LLMConfigurationError as error:
        logger.error("Gemini API key is not configured")
        raise HTTPException(
            status_code=503,
            detail="The AI service is not configured.",
        ) from error
    except LLMProviderError as error:
        logger.error("Gemini provider request failed")
        raise HTTPException(
            status_code=502,
            detail="The AI service is currently unavailable. Please try again later.",
        ) from error

    try:
        if conversation is None:
            conversation = Conversation(
                user_id=user.id,
                title=_conversation_title(request.message),
            )
            session.add(conversation)
            session.flush()

        now = datetime.now(UTC)
        conversation.updated_at = now
        conversation_id = conversation.id
        session.add_all(
            [
                Message(
                    conversation_id=conversation.id,
                    role="user",
                    content=request.message,
                    created_at=now,
                ),
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=ai_response,
                    created_at=now + timedelta(microseconds=1),
                ),
            ]
        )
        session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        raise _database_unavailable(error) from error

    return ChatResponse(response=ai_response, conversation_id=conversation_id)


@router.get(
    "/api/chat/conversations",
    response_model=list[ConversationSummary],
)
def list_conversations(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> list[ConversationSummary]:
    try:
        conversations = session.scalars(
            select(Conversation)
            .where(Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc())
        ).all()
    except SQLAlchemyError as error:
        raise _database_unavailable(error) from error

    return [
        ConversationSummary.model_validate(conversation)
        for conversation in conversations
    ]


@router.get(
    "/api/chat/conversations/{conversation_id}",
    response_model=ConversationHistory,
)
def get_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> ConversationHistory:
    try:
        conversation = session.scalar(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(
                Conversation.id == conversation_id,
                Conversation.user_id == user.id,
            )
        )
    except SQLAlchemyError as error:
        raise _database_unavailable(error) from error

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return ConversationHistory.model_validate(conversation)
