import uuid
from datetime import datetime

from pydantic import BaseModel


class AdminCountBreakdown(BaseModel):
    total: int
    counts: dict[str, int]


class AdminOverviewResponse(BaseModel):
    users: AdminCountBreakdown
    user_status: AdminCountBreakdown
    documents: AdminCountBreakdown
    ingestion_jobs: AdminCountBreakdown


class AdminIngestionJobItem(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    document_version_id: uuid.UUID
    version_number: int
    status: str
    attempt_count: int
    error_code: str | None
    error_message: str | None
    created_at: datetime


class AdminIngestionJobListResponse(BaseModel):
    items: list[AdminIngestionJobItem]
    total: int
    limit: int
    offset: int


class AdminAuditLogItem(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: uuid.UUID | None
    details: dict[str, object]
    created_at: datetime


class AdminAuditLogListResponse(BaseModel):
    items: list[AdminAuditLogItem]
    total: int
    limit: int
    offset: int
