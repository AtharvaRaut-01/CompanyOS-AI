import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies.auth import require_password_change_complete, require_roles
from app.models import User
from app.schemas.documents import (
    DocumentChunkInspectionResponse,
    DocumentDetailResponse,
    DocumentListItem,
    DocumentUploadResponse,
    DocumentVisibility,
    DocumentVisibilityUpdateRequest,
    IngestionJobResponse,
)
from app.services.document_service import (
    DocumentRequestError,
    get_manageable_document,
    get_manageable_ingestion_job,
    get_readable_active_chunk,
    get_readable_document,
    list_readable_documents,
    soft_delete_document,
    update_document_visibility,
    upload_document,
)


logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])


def _database_unavailable() -> HTTPException:
    logger.error("Database operation failed while processing a document request")
    return HTTPException(
        status_code=503,
        detail="The document service is currently unavailable.",
    )


@router.post(
    "/api/documents",
    response_model=DocumentUploadResponse,
    status_code=202,
)
def create_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=255),
    visibility: DocumentVisibility = Form(default=DocumentVisibility.COMPANY),
    user: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> DocumentUploadResponse:
    try:
        document, version, job = upload_document(
            session=session,
            user=user,
            source=file.file,
            filename=file.filename,
            content_type=file.content_type,
            title=title,
            visibility=visibility,
            settings=get_settings(),
        )
    except DocumentRequestError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
        ) from error

    return DocumentUploadResponse(
        document_id=document.id,
        version_id=version.id,
        job_id=job.id,
        status=job.status,
    )


@router.get("/api/documents", response_model=list[DocumentListItem])
def list_documents(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_password_change_complete),
    session: Session = Depends(get_db),
) -> list[DocumentListItem]:
    try:
        documents = list_readable_documents(
            session,
            user,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as error:
        raise _database_unavailable() from error
    return [DocumentListItem.model_validate(document) for document in documents]


@router.get(
    "/api/documents/{document_id}/versions/{version_id}/chunks/{chunk_id}",
    response_model=DocumentChunkInspectionResponse,
)
def inspect_document_chunk(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    chunk_id: uuid.UUID,
    user: User = Depends(require_password_change_complete),
    session: Session = Depends(get_db),
) -> DocumentChunkInspectionResponse:
    try:
        source = get_readable_active_chunk(
            session,
            document_id=document_id,
            version_id=version_id,
            chunk_id=chunk_id,
            user=user,
        )
    except SQLAlchemyError as error:
        raise _database_unavailable() from error
    if source is None:
        # Do not disclose whether any individual identifier exists.
        raise HTTPException(status_code=404, detail="Source excerpt not found.")
    document, version, chunk = source
    return DocumentChunkInspectionResponse(
        document_id=document.id,
        document_title=document.title,
        document_version_id=version.id,
        version_number=version.version_number,
        chunk_id=chunk.id,
        chunk_ordinal=chunk.ordinal,
        text=chunk.text,
        page_number=chunk.page_number,
        paragraph_number=chunk.paragraph_number,
        heading=chunk.heading,
    )


@router.get(
    "/api/documents/{document_id}",
    response_model=DocumentDetailResponse,
)
def get_document(
    document_id: uuid.UUID,
    user: User = Depends(require_password_change_complete),
    session: Session = Depends(get_db),
) -> DocumentDetailResponse:
    try:
        document = get_readable_document(session, document_id, user)
    except SQLAlchemyError as error:
        raise _database_unavailable() from error
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentDetailResponse.model_validate(document)


@router.get(
    "/api/ingestion-jobs/{job_id}",
    response_model=IngestionJobResponse,
)
def get_ingestion_job(
    job_id: uuid.UUID,
    user: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> IngestionJobResponse:
    try:
        job = get_manageable_ingestion_job(session, job_id, user)
    except SQLAlchemyError as error:
        raise _database_unavailable() from error
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found.")
    return IngestionJobResponse.model_validate(job)


@router.delete("/api/documents/{document_id}", status_code=200)
def delete_document(
    document_id: uuid.UUID,
    user: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        document = get_manageable_document(session, document_id, user)
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        soft_delete_document(session, document, user)
    except HTTPException:
        raise
    except SQLAlchemyError as error:
        session.rollback()
        raise _database_unavailable() from error

    return {"document_id": str(document_id), "status": "deleted"}


@router.patch(
    "/api/documents/{document_id}/visibility",
    response_model=DocumentDetailResponse,
)
def change_document_visibility(
    document_id: uuid.UUID,
    request: DocumentVisibilityUpdateRequest,
    user: User = Depends(require_roles("admin")),
    session: Session = Depends(get_db),
) -> DocumentDetailResponse:
    try:
        document = update_document_visibility(
            session,
            document_id,
            user,
            request.visibility,
        )
    except DocumentRequestError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
        ) from error
    except SQLAlchemyError as error:
        raise _database_unavailable() from error
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentDetailResponse.model_validate(document)
