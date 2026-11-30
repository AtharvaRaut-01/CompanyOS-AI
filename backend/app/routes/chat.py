import logging
import uuid
from time import perf_counter
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import require_password_change_complete
from app.models import (
    Conversation,
    Document,
    Message,
    MessageEvidenceDependency,
    User,
)
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationHistory,
    ConversationSummary,
    MessageResponse,
)
from app.services.llm_service import (
    GroundedEvidence,
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    generate_grounded_response,
    generate_response,
)
from app.services.document_retrieval import DocumentRetrievalService, RetrievalSource
from app.services.retrieval_contracts import (
    RetrievalRequest,
    RetrievalStrategy,
    RetrievedEvidence,
    StrategyRetrievalResult,
)
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy
from app.services.document_access import readable_document_predicate
from app.services.embedding_service import EmbeddingServiceError
from app.services.embedding_service import GeminiEmbeddingService
from app.services.conversation_memory import (
    ConversationContextMessage,
    build_contextual_retrieval_query,
    select_recent_history,
)


logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])
document_retrieval_service = DocumentRetrievalService()
retrieval_strategy: RetrievalStrategy = VectorRetrievalStrategy(
    retrieval_service=document_retrieval_service,
)
history_token_counter = GeminiEmbeddingService()
INSUFFICIENT_EVIDENCE_RESPONSE = (
    "I couldn't find relevant information in documents you are authorized "
    "to access, so I can't answer this from company documents."
)
REDACTED_HISTORY_RESPONSE = (
    "This grounded response is no longer available because one or more source "
    "documents are not accessible to you."
)


def _database_unavailable(error: SQLAlchemyError) -> HTTPException:
    logger.error("Database operation failed while processing chat")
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


def _vector_source(result: RetrievedEvidence) -> RetrievalSource:
    """Current vector candidates contain exactly one original chunk."""
    (passage,) = result.passages
    source = passage.source
    if result.evidence_id != str(source.chunk_id):
        raise ValueError("Vector evidence ID must identify its source chunk.")
    return source


def _citation_payload(result: RetrievedEvidence) -> dict[str, object]:
    source = _vector_source(result)
    return {
        "document_id": str(source.document_id),
        "document_version_id": str(source.document_version_id),
        "chunk_id": str(source.chunk_id),
        "document_title": source.document_title,
        "page_number": source.page_number,
        "paragraph_number": source.paragraph_number,
        "heading": source.heading,
    }


def _redact_inaccessible_history(
    messages: list[MessageResponse],
    session: Session,
    user: User,
) -> dict[uuid.UUID, list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]]:
    assistant_ids = {
        message.id
        for message in messages
        if message.role == "assistant" and message.answer_mode != "insufficient_evidence"
    }
    grounded_ids = {
        message.id
        for message in messages
        if message.role == "assistant" and message.answer_mode == "grounded"
    }
    if not assistant_ids:
        return {}

    dependencies = session.scalars(
        select(MessageEvidenceDependency).where(
            MessageEvidenceDependency.message_id.in_(assistant_ids),
            MessageEvidenceDependency.was_supplied.is_(True),
        )
    ).all()
    dependencies_by_message: dict[
        uuid.UUID, list[MessageEvidenceDependency]
    ] = {message_id: [] for message_id in assistant_ids}
    document_ids: set[uuid.UUID] = set()
    for dependency in dependencies:
        dependencies_by_message[dependency.message_id].append(dependency)
        document_ids.add(dependency.document_id)

    dependency_message_ids = {
        message_id
        for message_id, rows in dependencies_by_message.items()
        if rows
    }
    messages_requiring_validation = grounded_ids | dependency_message_ids
    if not messages_requiring_validation:
        return {}

    current_user = session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(
            User.id == user.id,
            User.is_active.is_(True),
            User.is_verified.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must change your password before accessing this resource.",
        )

    # An active version is also part of the dependency identity. Avoid treating
    # a document as valid just because a different supplied version is active.
    accessible_pairs = set(
        session.execute(
            select(Document.id, Document.active_version_id).where(
                Document.id.in_(document_ids),
                Document.deleted_at.is_(None),
                readable_document_predicate(current_user),
            )
            .order_by(Document.id)
            .with_for_update(of=Document)
        ).all()
    ) if document_ids else set()

    accessible_dependencies: dict[
        uuid.UUID, list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]
    ] = {}
    for message in messages:
        if message.id not in messages_requiring_validation:
            continue
        message_dependencies = dependencies_by_message[message.id]
        inaccessible = (
            message.id in grounded_ids and not message_dependencies
        ) or any(
            (dependency.document_id, dependency.document_version_id)
            not in accessible_pairs
            for dependency in message_dependencies
        )
        if inaccessible:
            message.content = REDACTED_HISTORY_RESPONSE
            message.answer_mode = "insufficient_evidence"
            message.citations = []
            continue
        accessible_dependencies[message.id] = [
            (dependency.document_id, dependency.document_version_id, dependency.chunk_id)
            for dependency in message_dependencies
        ]
    return accessible_dependencies


def _load_conversation_context(
    *,
    session: Session,
    user: User,
    conversation_id: uuid.UUID | None,
    token_budget: int,
    max_messages: int,
) -> tuple[list[ConversationContextMessage], set[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]]:
    if conversation_id is None or token_budget <= 0 or max_messages <= 0:
        return [], set()

    stored_messages = session.scalars(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(max_messages)
    ).all()
    stored_messages.reverse()
    history_messages = [
        MessageResponse.model_validate(message) for message in stored_messages
    ]
    dependencies_by_message = _redact_inaccessible_history(
        history_messages,
        session,
        user,
    )
    session.rollback()

    candidates = [
        ConversationContextMessage(
            role=message.role,
            content=message.content,
            message_id=message.id,
        )
        for message in history_messages
    ]
    try:
        selected = select_recent_history(
            candidates,
            token_budget=token_budget,
            max_messages=max_messages,
            token_counter=history_token_counter.count_tokens,
        )
    except EmbeddingServiceError as error:
        logger.warning(
            "Gemini token counting failed; using local history estimate (%s)",
            error.code,
        )
        selected = select_recent_history(
            candidates,
            token_budget=token_budget,
            max_messages=max_messages,
        )

    selected_dependencies = {
        dependency
        for message in selected
        if message.role == "assistant"
        and message.message_id is not None
        for dependency in dependencies_by_message.get(message.message_id, [])
    }
    return selected, selected_dependencies


def _revalidate_before_commit(
    session: Session,
    user_id: uuid.UUID,
    evidence_dependencies: set[tuple[uuid.UUID, uuid.UUID]],
) -> User:
    """Refresh identity and evidence after the external model call.

    The locks are held until the answer and provenance commit, serializing
    permission mutations that use normal row updates against this response.
    """
    session.rollback()
    current_user = session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(
            User.id == user_id,
            User.is_active.is_(True),
            User.is_verified.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account access changed while generating the response.",
        )
    if current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access changed while generating the response.",
        )

    if evidence_dependencies:
        rows = session.execute(
            select(Document.id, Document.active_version_id)
            .where(
                Document.id.in_(
                    {document_id for document_id, _ in evidence_dependencies}
                ),
                Document.deleted_at.is_(None),
                readable_document_predicate(current_user),
            )
            .order_by(Document.id)
            .with_for_update(of=Document)
        ).all()
        accessible = set(rows)
        if not evidence_dependencies.issubset(accessible):
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Document access changed while generating the response. Please retry.",
            )
    return current_user


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    user: User = Depends(require_password_change_complete),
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

    settings = get_settings()
    try:
        history, memory_dependencies = _load_conversation_context(
            session=session,
            user=user,
            conversation_id=conversation.id if conversation is not None else None,
            token_budget=settings.CHAT_HISTORY_TOKEN_BUDGET,
            max_messages=settings.CHAT_HISTORY_MAX_MESSAGES,
        )
    except SQLAlchemyError as error:
        raise _database_unavailable(error) from error

    request_id = uuid.uuid4().hex
    answer_mode = request.answer_mode
    citations: list[dict[str, object]] = []
    retrieved_results: tuple[RetrievedEvidence, ...] = ()
    usable_results: list[RetrievedEvidence] = []
    supplied_chunk_ids: set[uuid.UUID] = set()
    if answer_mode == "grounded":
        try:
            started = perf_counter()
            retrieval_results: StrategyRetrievalResult = retrieval_strategy.retrieve(
                session,
                request=RetrievalRequest(
                    query=build_contextual_retrieval_query(history, request.message),
                    user=user,
                    top_k=document_retrieval_service.top_k,
                ),
            )
            retrieved_results = retrieval_results.evidence
            logger.info("rag_retrieval request=%s chunks=%d ms=%.1f", request_id, len(retrieved_results), (perf_counter()-started)*1000)
        except EmbeddingServiceError as error:
            logger.error("Gemini query embedding failed: %s", error.code)
            raise HTTPException(
                status_code=503 if error.retriable else 502,
                detail=(
                    "Document retrieval is temporarily unavailable."
                    if error.retriable
                    else "Document retrieval could not process this request."
                ),
            ) from error
        except SQLAlchemyError as error:
            raise _database_unavailable(error) from error

        usable_results = [
            result
            for result in retrieved_results
            if result.text.strip()
        ]
        if not usable_results:
            answer_mode = "insufficient_evidence"
            ai_response = INSUFFICIENT_EVIDENCE_RESPONSE
        else:
            evidence = []
            for result in usable_results:
                source = _vector_source(result)
                evidence.append(GroundedEvidence(
                    source_id=str(source.chunk_id),
                    document_title=source.document_title,
                    text=result.passages[0].text,
                    page_number=source.page_number,
                    paragraph_number=source.paragraph_number,
                    heading=source.heading,
                ))
            supplied_chunk_ids = {
                _vector_source(result).chunk_id for result in usable_results
            }

    # History and retrieval results are fully materialized. Release their read
    # transaction and row locks before waiting on the external model provider;
    # current authorization is locked and checked again before persistence.
    conversation_id = conversation.id if conversation is not None else None
    user_id = user.id
    session.rollback()

    try:
        generation_started = perf_counter()
        if answer_mode == "general":
            if history:
                ai_response = generate_response(request.message, history=history)
            else:
                ai_response = generate_response(request.message)
        elif answer_mode == "grounded":
            if history:
                grounded_generation = generate_grounded_response(
                    request.message,
                    evidence,
                    history=history,
                )
            else:
                grounded_generation = generate_grounded_response(
                    request.message,
                    evidence,
                )
            sources_by_id = {
                str(_vector_source(result).chunk_id): result
                for result in usable_results
            }
            valid_ids = set(grounded_generation.citation_ids).issubset(sources_by_id)
            citations = [
                _citation_payload(sources_by_id[source_id])
                for source_id in dict.fromkeys(grounded_generation.citation_ids)
            ] if valid_ids else []
            if citations:
                ai_response = grounded_generation.answer
            else:
                answer_mode = "insufficient_evidence"
                ai_response = INSUFFICIENT_EVIDENCE_RESPONSE
        logger.info("chat_generation request=%s mode=%s outcome=%s ms=%.1f", request_id, request.answer_mode, answer_mode, (perf_counter()-generation_started)*1000)
    except LLMRateLimitError as error:
        logger.warning("Gemini rate limit reached request=%s", request_id)
        raise HTTPException(
            status_code=429,
            detail="The AI service is rate limited. Please try again later.",
        ) from error
    except LLMConfigurationError as error:
        logger.error("Gemini API key is not configured request=%s", request_id)
        raise HTTPException(
            status_code=503,
            detail="The AI service is not configured.",
        ) from error
    except LLMProviderError as error:
        logger.error("Gemini provider request failed request=%s", request_id)
        raise HTTPException(
            status_code=502,
            detail="The AI service is currently unavailable. Please try again later.",
        ) from error

    try:
        final_dependencies = {
            (document_id, version_id)
            for document_id, version_id, _chunk_id in memory_dependencies
        } if answer_mode != "insufficient_evidence" else set()
        if answer_mode == "grounded":
            final_dependencies.update(
                (_vector_source(result).document_id, _vector_source(result).document_version_id)
                for result in usable_results
            )
        user = _revalidate_before_commit(
            session,
            user_id,
            final_dependencies,
        )
        if conversation_id is not None:
            conversation = _get_owned_conversation(conversation_id, user.id, session)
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
        stored_citations = [
            {**citation, "authorization_policy_version": 1}
            for citation in citations
        ]
        user_message = Message(
                    conversation_id=conversation.id,
                    role="user",
                    content=request.message,
                    created_at=now,
                    answer_mode="general",
                    citations=[],
                )
        assistant_message = Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=ai_response,
                    created_at=now + timedelta(microseconds=1),
                    answer_mode=answer_mode,
                    citations=stored_citations,
                )
        session.add_all([user_message, assistant_message])
        session.flush()
        if request.answer_mode == "grounded" and retrieved_results:
            cited_chunk_ids = {
                uuid.UUID(str(citation["chunk_id"]))
                for citation in citations
            }
            provenance_by_chunk: dict[uuid.UUID, dict[str, object]] = {}
            for result in retrieved_results:
                source = _vector_source(result)
                provenance_by_chunk[source.chunk_id] = {
                    "document_id": source.document_id,
                    "document_version_id": source.document_version_id,
                    "was_retrieved": True,
                    "was_supplied": source.chunk_id in supplied_chunk_ids,
                    "was_cited": source.chunk_id in cited_chunk_ids
                    and source.chunk_id in supplied_chunk_ids,
                }
        else:
            provenance_by_chunk = {}

        if answer_mode != "insufficient_evidence":
            for document_id, version_id, chunk_id in memory_dependencies:
                provenance_by_chunk.setdefault(
                    chunk_id,
                    {
                        "document_id": document_id,
                        "document_version_id": version_id,
                        "was_retrieved": False,
                        "was_supplied": True,
                        "was_cited": False,
                    },
                )
                provenance_by_chunk[chunk_id]["was_supplied"] = True
        if provenance_by_chunk:
            session.add_all(
                MessageEvidenceDependency(
                    message_id=assistant_message.id,
                    chunk_id=chunk_id,
                    **provenance,
                )
                for chunk_id, provenance in provenance_by_chunk.items()
            )
        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except SQLAlchemyError as error:
        session.rollback()
        raise _database_unavailable(error) from error

    return ChatResponse(
        response=ai_response,
        conversation_id=conversation_id,
        answer_mode=answer_mode,
        citations=citations,
    )


@router.get(
    "/api/chat/conversations",
    response_model=list[ConversationSummary],
)
def list_conversations(
    user: User = Depends(require_password_change_complete),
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
    user: User = Depends(require_password_change_complete),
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
    try:
        history = ConversationHistory.model_validate(conversation)
        _redact_inaccessible_history(
            history.messages,
            session,
            user,
        )
    except SQLAlchemyError as error:
        raise _database_unavailable(error) from error
    return history
