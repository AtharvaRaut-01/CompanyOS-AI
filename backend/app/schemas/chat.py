import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


AnswerMode = Literal["general", "grounded", "insufficient_evidence"]


class CitationResponse(BaseModel):
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    chunk_id: uuid.UUID
    document_title: str
    page_number: int | None
    paragraph_number: int | None
    heading: str | None


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    conversation_id: uuid.UUID | None = None
    answer_mode: Literal["general", "grounded"] = "general"


class ChatResponse(BaseModel):
    response: str
    conversation_id: uuid.UUID
    answer_mode: AnswerMode
    citations: list[CitationResponse]


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    answer_mode: AnswerMode
    citations: list[CitationResponse]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationHistory(ConversationSummary):
    messages: list[MessageResponse]
