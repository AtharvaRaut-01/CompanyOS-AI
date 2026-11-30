import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import require_roles
from app.models import AdminAuditLog, Document, DocumentVersion, IngestionJob, Role, User
from app.schemas.admin import (
    AdminAuditLogItem,
    AdminAuditLogListResponse,
    AdminCountBreakdown,
    AdminIngestionJobItem,
    AdminIngestionJobListResponse,
    AdminOverviewResponse,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["administration"])
USER_ROLES = ("employee", "hr", "admin")
DOCUMENT_VISIBILITIES = ("COMPANY", "HR_ONLY", "PRIVATE")
INGESTION_STATUSES = ("pending", "running", "complete", "failed", "needs_ocr")


def _unavailable(error: SQLAlchemyError) -> HTTPException:
    logger.exception("Database operation failed while loading administration data")
    return HTTPException(status_code=503, detail="Administration data is currently unavailable.")


@router.get("/overview", response_model=AdminOverviewResponse)
def get_overview(
    _admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> AdminOverviewResponse:
    try:
        role_rows = session.execute(
            select(Role.name, func.count(User.id)).outerjoin(User).group_by(Role.name)
        ).all()
        active_rows = session.execute(
            select(User.is_active, func.count(User.id)).group_by(User.is_active)
        ).all()
        document_rows = session.execute(
            select(Document.visibility, func.count(Document.id))
            .where(Document.deleted_at.is_(None))
            .group_by(Document.visibility)
        ).all()
        job_rows = session.execute(
            select(IngestionJob.status, func.count(IngestionJob.id))
            .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(Document.deleted_at.is_(None))
            .group_by(IngestionJob.status)
        ).all()
    except SQLAlchemyError as error:
        raise _unavailable(error) from error

    roles = {name: 0 for name in USER_ROLES}
    roles.update({name: count for name, count in role_rows if name in roles})
    user_status = {"active": 0, "inactive": 0}
    user_status.update({"active" if active else "inactive": count for active, count in active_rows})
    documents = {name: 0 for name in DOCUMENT_VISIBILITIES}
    documents.update({name: count for name, count in document_rows if name in documents})
    jobs = {name: 0 for name in INGESTION_STATUSES}
    jobs.update({name: count for name, count in job_rows if name in jobs})
    return AdminOverviewResponse(
        users=AdminCountBreakdown(total=sum(roles.values()), counts=roles),
        user_status=AdminCountBreakdown(total=sum(user_status.values()), counts=user_status),
        documents=AdminCountBreakdown(total=sum(documents.values()), counts=documents),
        ingestion_jobs=AdminCountBreakdown(total=sum(jobs.values()), counts=jobs),
    )


@router.get("/ingestion-jobs", response_model=AdminIngestionJobListResponse)
def list_ingestion_jobs(
    job_status: str | None = Query(
        default=None,
        alias="status",
        pattern="^(pending|running|complete|failed|needs_ocr)$",
    ),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> AdminIngestionJobListResponse:
    conditions = [Document.deleted_at.is_(None)]
    if job_status:
        conditions.append(IngestionJob.status == job_status)
    base = (
        select(IngestionJob, DocumentVersion, Document)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(*conditions)
    )
    try:
        total = session.scalar(
            select(func.count(IngestionJob.id))
            .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(*conditions)
        ) or 0
        rows = session.execute(
            base.order_by(IngestionJob.created_at.desc(), IngestionJob.id)
            .limit(limit)
            .offset(offset)
        ).all()
    except SQLAlchemyError as error:
        raise _unavailable(error) from error

    return AdminIngestionJobListResponse(
        items=[
            AdminIngestionJobItem(
                id=job.id,
                document_id=document.id,
                document_title=document.title,
                document_version_id=version.id,
                version_number=version.version_number,
                status=job.status,
                attempt_count=job.attempt_count,
                error_code=job.error_code,
                error_message=job.error_message,
                created_at=job.created_at,
            )
            for job, version, document in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/audit-logs", response_model=AdminAuditLogListResponse)
def list_audit_logs(
    action: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> AdminAuditLogListResponse:
    conditions = [AdminAuditLog.action == action] if action else []
    try:
        total = session.scalar(
            select(func.count(AdminAuditLog.id)).where(*conditions)
        ) or 0
        events = session.scalars(
            select(AdminAuditLog)
            .where(*conditions)
            .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    except SQLAlchemyError as error:
        raise _unavailable(error) from error

    return AdminAuditLogListResponse(
        items=[
            AdminAuditLogItem(
                id=event.id,
                actor_user_id=event.actor_user_id,
                action=event.action,
                target_type=event.target_type,
                target_id=event.target_id,
                details=event.event_details,
                created_at=event.created_at,
            )
            for event in events
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
