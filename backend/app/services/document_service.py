from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.models import Document, DocumentChunk, DocumentVersion, IngestionJob, User
from app.schemas.documents import DocumentVisibility
from app.services.audit import record_admin_audit
from app.services.document_access import (
    is_admin,
    manageable_document_predicate,
    readable_document_predicate,
)
from app.services.document_extraction import (
    DocumentExtractionError,
    validate_document_container,
)
from app.services.document_storage import (
    EmptyUploadError,
    StorageError,
    StoredFile,
    UploadTooLargeError,
    delete_storage_file,
    resolve_storage_file,
    store_upload,
)


logger = logging.getLogger(__name__)
SUPPORTED_MIME_TYPES = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".txt": ("txt", "text/plain"),
}
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


class DocumentRequestError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def upload_document(
    *,
    session: Session,
    user: User,
    source: BinaryIO,
    filename: str | None,
    content_type: str | None,
    title: str | None,
    visibility: DocumentVisibility,
    settings: Settings,
) -> tuple[Document, DocumentVersion, IngestionJob]:
    if not is_admin(user):
        raise DocumentRequestError(
            403,
            "Only administrators can upload documents.",
        )

    original_filename = _safe_original_filename(filename)
    extension = PureWindowsPath(original_filename).suffix.lower()
    file_type_and_mime = SUPPORTED_MIME_TYPES.get(extension)
    if file_type_and_mime is None:
        raise DocumentRequestError(415, "Only PDF, DOCX, and TXT files are supported.")

    file_type, required_mime_type = file_type_and_mime
    supplied_mime_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if supplied_mime_type != required_mime_type:
        raise DocumentRequestError(415, "The file extension and media type do not match.")

    normalized_title = (title or PureWindowsPath(original_filename).stem).strip()
    if not normalized_title:
        raise DocumentRequestError(422, "Document title cannot be blank.")
    if len(normalized_title) > 255:
        raise DocumentRequestError(422, "Document title cannot exceed 255 characters.")

    try:
        stored_file = store_upload(
            source=source,
            extension=extension,
            storage_directory=settings.DOCUMENT_STORAGE_DIR,
            maximum_size=settings.DOCUMENT_MAX_UPLOAD_SIZE_BYTES,
        )
    except UploadTooLargeError as error:
        raise DocumentRequestError(413, "The uploaded file exceeds the maximum size.") from error
    except EmptyUploadError as error:
        raise DocumentRequestError(400, "The uploaded file is empty.") from error
    except StorageError as error:
        logger.error("Private document storage failed")
        raise DocumentRequestError(503, "Document storage is currently unavailable.") from error

    try:
        stored_path = resolve_storage_file(
            stored_file.storage_key,
            settings.DOCUMENT_STORAGE_DIR,
        )
        validate_document_container(stored_path, file_type)
        document, version, job = _persist_upload(
            session=session,
            user=user,
            stored_file=stored_file,
            filename=original_filename,
            title=normalized_title,
            visibility=visibility,
        )
    except DocumentExtractionError as error:
        _cleanup_upload(stored_file, settings)
        raise DocumentRequestError(400, error.safe_message) from error
    except SQLAlchemyError as error:
        session.rollback()
        _cleanup_upload(stored_file, settings)
        logger.error("Database operation failed while creating a document upload")
        raise DocumentRequestError(503, "The document upload could not be saved.") from error
    except StorageError as error:
        _cleanup_upload(stored_file, settings)
        logger.error("Stored document validation failed")
        raise DocumentRequestError(503, "Document storage is currently unavailable.") from error

    return document, version, job


def list_readable_documents(
    session: Session,
    user: User,
    *,
    limit: int,
    offset: int,
) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .where(
                Document.deleted_at.is_(None),
                readable_document_predicate(user),
            )
            .order_by(Document.created_at.desc(), Document.id)
            .limit(limit)
            .offset(offset)
        ).all()
    )


def get_readable_document(
    session: Session,
    document_id: uuid.UUID,
    user: User,
) -> Document | None:
    return session.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            readable_document_predicate(user),
        )
    )


def get_readable_active_chunk(
    session: Session,
    *,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    chunk_id: uuid.UUID,
    user: User,
) -> tuple[Document, DocumentVersion, DocumentChunk] | None:
    """Return only a readable chunk from the document's current usable version.

    The three identifiers are checked as one relationship. This prevents a
    client from substituting a version or chunk identifier from another source.
    """
    row = session.execute(
        select(Document, DocumentVersion, DocumentChunk)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .join(DocumentChunk, DocumentChunk.document_version_id == DocumentVersion.id)
        .where(
            Document.id == document_id,
            DocumentVersion.id == version_id,
            DocumentChunk.id == chunk_id,
            Document.active_version_id == DocumentVersion.id,
            Document.deleted_at.is_(None),
            DocumentVersion.extraction_status == "complete",
            DocumentVersion.embedding_status == "complete",
            DocumentChunk.embedding.is_not(None),
            readable_document_predicate(user),
        )
    ).one_or_none()
    return row if row is not None else None


def get_manageable_document(
    session: Session,
    document_id: uuid.UUID,
    user: User,
) -> Document | None:
    return session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.deleted_at.is_(None),
            manageable_document_predicate(user),
        )
    )


def get_manageable_ingestion_job(
    session: Session,
    job_id: uuid.UUID,
    user: User,
) -> IngestionJob | None:
    return session.scalar(
        select(IngestionJob)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            IngestionJob.id == job_id,
            manageable_document_predicate(user),
        )
    )


def update_document_visibility(
    session: Session,
    document_id: uuid.UUID,
    user: User,
    visibility: DocumentVisibility,
) -> Document | None:
    if not is_admin(user):
        raise DocumentRequestError(
            403,
            "Only administrators can change document classifications.",
        )

    document = get_manageable_document(session, document_id, user)
    if document is None:
        return None

    previous_visibility = document.visibility
    document.visibility = visibility.value
    try:
        if previous_visibility != visibility.value:
            record_admin_audit(
                session,
                actor_user_id=user.id,
                action="document.classification_changed",
                target_type="document",
                target_id=document.id,
                details={
                    "previous_visibility": previous_visibility,
                    "new_visibility": visibility.value,
                },
            )
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return document


def soft_delete_document(
    session: Session,
    document: Document,
    user: User,
) -> None:
    if not is_admin(user):
        raise DocumentRequestError(
            403,
            "Only administrators can delete documents.",
        )

    deleted_at = datetime.now(UTC)
    document.deleted_at = deleted_at
    document.updated_at = deleted_at
    active_jobs = session.execute(
        select(IngestionJob, DocumentVersion)
        .join(
            DocumentVersion,
            IngestionJob.document_version_id == DocumentVersion.id,
        )
        .where(
            DocumentVersion.document_id == document.id,
            IngestionJob.status.in_(("pending", "running")),
        )
    ).all()
    for job, version in active_jobs:
        job.status = "failed"
        job.error_code = "document_deleted"
        job.error_message = "Processing stopped because the document was deleted."
        job.claimed_at = None
        job.lease_expires_at = None
        job.lease_token = None
        if version.extraction_status != "complete":
            version.extraction_status = "failed"
        elif version.embedding_status != "complete":
            version.embedding_status = "failed"
    record_admin_audit(
        session,
        actor_user_id=user.id,
        action="document.deleted",
        target_type="document",
        target_id=document.id,
        details={"interrupted_ingestion_jobs": len(active_jobs)},
    )
    session.commit()


def _persist_upload(
    *,
    session: Session,
    user: User,
    stored_file: StoredFile,
    filename: str,
    title: str,
    visibility: DocumentVisibility,
) -> tuple[Document, DocumentVersion, IngestionJob]:
    document = Document(
        owner_id=user.id,
        title=title,
        original_filename=filename,
        visibility=visibility.value,
    )
    version = DocumentVersion(
        document=document,
        version_number=1,
        content_hash=stored_file.content_hash,
        storage_key=stored_file.storage_key,
        file_size=stored_file.file_size,
        extraction_status="pending",
        embedding_status="pending",
    )
    job = IngestionJob(document_version=version, status="pending")
    session.add(document)
    session.flush()
    record_admin_audit(
        session,
        actor_user_id=user.id,
        action="document.uploaded",
        target_type="document",
        target_id=document.id,
        details={
            "visibility": visibility.value,
            "document_version_id": str(version.id),
            "ingestion_job_id": str(job.id),
        },
    )
    session.commit()
    return document, version, job


def _safe_original_filename(filename: str | None) -> str:
    if filename is None or "\x00" in filename:
        raise DocumentRequestError(400, "A valid document filename is required.")
    basename = PureWindowsPath(filename.replace("/", "\\")).name.strip()
    basename = _CONTROL_CHARACTERS.sub("", basename)
    if basename in {"", ".", ".."} or len(basename) > 255:
        raise DocumentRequestError(400, "A valid document filename is required.")
    return basename


def _cleanup_upload(stored_file: StoredFile, settings: Settings) -> None:
    try:
        delete_storage_file(stored_file.storage_key, settings.DOCUMENT_STORAGE_DIR)
    except StorageError:
        logger.error("Failed to clean up an uncommitted document upload")
