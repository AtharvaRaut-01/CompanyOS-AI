import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


AnswerMode = Literal["general", "grounded", "insufficient_evidence"]
CHAT_MESSAGE_MAX_CHARACTERS = 8_000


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

    message: str = Field(
        min_length=1,
        max_length=CHAT_MESSAGE_MAX_CHARACTERS,
        description=(
            f"Chat message containing 1 to {CHAT_MESSAGE_MAX_CHARACTERS} "
            "Unicode characters, with at least one non-whitespace character."
        ),
    )
    conversation_id: uuid.UUID | None = None
    answer_mode: Literal["general", "grounded"] = "general"

    @field_validator("message")
    @classmethod
    def message_must_contain_non_whitespace(cls, message: str) -> str:
        if not message.strip():
            raise ValueError("Message cannot be empty or whitespace only.")
        return message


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
