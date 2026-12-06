import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict


class DocumentVisibility(str, Enum):
    COMPANY = "COMPANY"
    HR_ONLY = "HR_ONLY"
    PRIVATE = "PRIVATE"


class DocumentUploadResponse(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    job_id: uuid.UUID
    status: str


class DocumentVisibilityUpdateRequest(BaseModel):
    visibility: DocumentVisibility


class DocumentListItem(BaseModel):
    id: uuid.UUID
    title: str
    original_filename: str
    visibility: DocumentVisibility
    active_version_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentVersionResponse(BaseModel):
    id: uuid.UUID
    version_number: int
    extraction_status: str
    embedding_status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentDetailResponse(DocumentListItem):
    versions: list[DocumentVersionResponse]


class DocumentChunkInspectionResponse(BaseModel):
    document_id: uuid.UUID
    document_title: str
    document_version_id: uuid.UUID
    version_number: int
    chunk_id: uuid.UUID
    chunk_ordinal: int
    text: str
    page_number: int | None
    paragraph_number: int | None
    heading: str | None


class IngestionJobResponse(BaseModel):
    id: uuid.UUID
    document_version_id: uuid.UUID
    status: str
    attempt_count: int
    error_code: str | None
    error_message: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
