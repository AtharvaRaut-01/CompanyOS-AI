from __future__ import annotations

import logging
import math
import time
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Callable, Protocol, Sequence

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import SessionLocal
from app.models import Document, DocumentChunk, DocumentVersion, IngestionJob
from app.services.document_chunking import DocumentChunkData, chunk_extraction
from app.services.document_extraction import (
    DocumentExtractionError,
    ExtractedLocation,
    ExtractionResult,
    extract_document,
)
from app.services.embedding_service import (
    EMBEDDING_DIMENSIONS,
    EmbeddingServiceError,
    GeminiEmbeddingService,
)
from app.services.audit import record_admin_audit
from app.services.document_storage import StorageError, resolve_storage_file


logger = logging.getLogger(__name__)
LEASE_DURATION = timedelta(minutes=5)
EXTRACTOR_VERSION = "document-extraction-v2"
SessionFactory = Callable[[], Session]


class EmbeddingProvider(Protocol):
    def count_tokens(self, text: str) -> int: ...

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        document_title: str,
    ) -> list[list[float]]: ...


def claim_next_job(
    session: Session,
    *,
    maximum_attempts: int,
    now: datetime | None = None,
    lease_duration: timedelta = LEASE_DURATION,
) -> tuple[uuid.UUID, uuid.UUID] | None:
    current_time = now or datetime.now(UTC)

    deleted_rows = session.execute(
        select(IngestionJob, DocumentVersion)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            Document.deleted_at.is_not(None),
            IngestionJob.status.in_(("pending", "running")),
        )
        .with_for_update(of=IngestionJob, skip_locked=True)
    ).all()
    for deleted_job, deleted_version in deleted_rows:
        deleted_job.status = "failed"
        deleted_job.error_code = "document_deleted"
        deleted_job.error_message = "Processing stopped because the document was deleted."
        _clear_lease(deleted_job)
        if deleted_version.extraction_status != "complete":
            deleted_version.extraction_status = "failed"
        elif deleted_version.embedding_status != "complete":
            deleted_version.embedding_status = "failed"

    exhausted_jobs = session.scalars(
        select(IngestionJob)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            Document.deleted_at.is_(None),
            IngestionJob.status == "running",
            IngestionJob.lease_expires_at <= current_time,
            IngestionJob.attempt_count >= maximum_attempts,
        )
        .with_for_update(skip_locked=True)
    ).all()
    for exhausted_job in exhausted_jobs:
        exhausted_job.status = "failed"
        exhausted_job.error_code = "attempts_exhausted"
        exhausted_job.error_message = (
            "Processing stopped after the maximum number of attempts."
        )
        exhausted_job.claimed_at = None
        exhausted_job.lease_expires_at = None
        exhausted_job.lease_token = None
        version = session.get(DocumentVersion, exhausted_job.document_version_id)
        if version is not None:
            if version.extraction_status == "complete":
                version.embedding_status = "failed"
            else:
                version.extraction_status = "failed"

    candidate = session.scalar(
        select(IngestionJob)
        .join(DocumentVersion, IngestionJob.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            Document.deleted_at.is_(None),
            IngestionJob.attempt_count < maximum_attempts,
            or_(
                IngestionJob.status == "pending",
                and_(
                    IngestionJob.status == "running",
                    IngestionJob.lease_expires_at <= current_time,
                ),
                and_(
                    IngestionJob.status == "complete",
                    DocumentVersion.embedding_status != "complete",
                ),
            ),
        )
        .order_by(IngestionJob.created_at, IngestionJob.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if candidate is None:
        session.commit()
        return None

    lease_token = uuid.uuid4()
    candidate.status = "running"
    candidate.attempt_count += 1
    candidate.claimed_at = current_time
    candidate.lease_expires_at = current_time + lease_duration
    candidate.lease_token = lease_token
    candidate.error_code = None
    candidate.error_message = None
    version = session.get(DocumentVersion, candidate.document_version_id)
    if version is not None and version.extracted_text is None:
        version.extraction_status = "running"
    result = (candidate.id, lease_token)
    session.commit()
    return result


def run_worker_once(
    session_factory: SessionFactory | sessionmaker[Session] | None = None,
    *,
    settings: Settings | None = None,
    embedding_service: EmbeddingProvider | None = None,
) -> bool:
    factory = session_factory or SessionLocal
    if factory is None:
        raise RuntimeError("DATABASE_URL must be configured to run the ingestion worker.")

    current_settings = settings or get_settings()
    with factory() as session:
        claimed = claim_next_job(
            session,
            maximum_attempts=current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
            lease_duration=timedelta(
                seconds=current_settings.DOCUMENT_WORKER_LEASE_SECONDS
            ),
        )
    if claimed is None:
        return False

    job_id, lease_token = claimed
    started = time.perf_counter()
    logger.info("[INFO] Job claimed.")
    with factory() as session:
        job = session.get(IngestionJob, job_id)
        if (
            job is None
            or job.status != "running"
            or job.lease_token != lease_token
        ):
            return True
        version = session.get(DocumentVersion, job.document_version_id)
        if version is None:
            _record_failure(
                factory,
                job_id,
                lease_token,
                current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
                code="document_version_missing",
                message="The document version is unavailable.",
                retriable=False,
                stage="extraction",
            )
            return True
        storage_key = version.storage_key
        document = session.get(Document, version.document_id)
        if document is None:
            _record_failure(
                factory,
                job_id,
                lease_token,
                current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
                code="document_missing",
                message="The document is unavailable.",
                retriable=False,
                stage="extraction",
            )
            return True
        document_title = document.title
        extraction_is_persisted = (
            version.extraction_status == "complete"
            and version.extractor_version == EXTRACTOR_VERSION
            and version.extracted_text is not None
            and version.extraction_locations is not None
        )
        persisted_text = version.extracted_text
        persisted_locations = version.extraction_locations

    failure_stage = "embedding" if extraction_is_persisted else "extraction"
    try:
        if extraction_is_persisted:
            result = _restore_extraction(persisted_text, persisted_locations)
        else:
            stored_path = resolve_storage_file(
                storage_key,
                current_settings.DOCUMENT_STORAGE_DIR,
            )
            result = extract_document(stored_path, stored_path.suffix.lstrip("."))
            logger.info("[INFO] Text extraction completed.")
            if not _persist_extraction(factory, job_id, lease_token, result):
                return True
        failure_stage = "embedding"

        if result.status == "needs_ocr":
            _record_needs_ocr(factory, job_id, lease_token, result)
            logger.info("[INFO] Document requires OCR.")
            return True

        service = embedding_service or GeminiEmbeddingService(
            settings=current_settings
        )

        def count_tokens(text: str) -> int:
            if not _renew_lease(
                factory,
                job_id,
                lease_token,
                current_settings.DOCUMENT_WORKER_LEASE_SECONDS,
                current_settings.DOCUMENT_WORKER_LEASE_RENEWAL_SECONDS,
            ):
                raise EmbeddingServiceError(
                    "ingestion_lease_lost",
                    "Document processing lease was lost.",
                    retriable=True,
                )
            return service.count_tokens(text)

        chunks = chunk_extraction(
            result,
            count_tokens,
            settings=current_settings,
        )
        if not chunks:
            raise EmbeddingServiceError(
                "no_usable_chunks",
                "No usable text chunks were produced.",
                retriable=False,
            )
        logger.info("[INFO] Chunking completed.")
        chunk_ids = _persist_chunks(
            factory,
            job_id,
            lease_token,
            chunks,
            current_settings.GEMINI_EMBEDDING_MODEL,
        )
        if chunk_ids is None:
            return True
        if not _embed_missing_chunks(
            factory,
            chunk_ids,
            document_title,
            service,
            current_settings,
            job_id=job_id,
            lease_token=lease_token,
        ):
            return True
        logger.info("[INFO] Embeddings generated.")
        logger.info("[INFO] Vectors persisted.")
        if _finalize_version(
            factory,
            job_id,
            lease_token,
            current_settings.GEMINI_EMBEDDING_MODEL,
        ):
            logger.info("[INFO] Document version ready.")
            logger.info("[INFO] Job completed.")
    except EmbeddingServiceError as error:
        _record_failure(
            factory,
            job_id,
            lease_token,
            current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
            code=error.code,
            message=error.safe_message,
            retriable=error.retriable,
            stage="embedding",
        )
    except DocumentExtractionError as error:
        _record_failure(
            factory,
            job_id,
            lease_token,
            current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
            code=error.code,
            message=error.safe_message,
            retriable=error.retriable,
            stage="extraction",
        )
    except StorageError:
        _record_failure(
            factory,
            job_id,
            lease_token,
            current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
            code="storage_unavailable",
            message="The stored document could not be read.",
            retriable=True,
            stage="extraction",
        )
    except Exception:
        logger.error("Unexpected document ingestion failure; details withheld")
        _record_failure(
            factory,
            job_id,
            lease_token,
            current_settings.DOCUMENT_MAX_INGESTION_ATTEMPTS,
            code="internal_error",
            message="Document processing failed unexpectedly.",
            retriable=True,
            stage=failure_stage,
        )
    finally:
        logger.info("ingestion_attempt job=%s elapsed_ms=%.1f", job_id, (time.perf_counter()-started)*1000)
    return True


def run_worker_forever() -> None:
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL must be configured to run the ingestion worker.")
    settings = get_settings()
    logger.info("[INFO] Ingestion worker started.")
    while True:
        try:
            claimed = run_worker_once(settings=settings)
        except SQLAlchemyError:
            logger.error("Database operation failed in document ingestion worker")
            claimed = False
        if not claimed:
            time.sleep(settings.DOCUMENT_WORKER_POLL_INTERVAL_SECONDS)


def _persist_extraction(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    result: ExtractionResult,
) -> bool:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return False
        version = session.get(DocumentVersion, job.document_version_id)
        if version is None:
            return False
        version.extracted_text = result.text
        version.extraction_locations = [
            asdict(location) for location in result.locations
        ]
        version.extraction_status = result.status
        version.extractor_version = EXTRACTOR_VERSION
        session.commit()
        return True


def _record_needs_ocr(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    result: ExtractionResult,
) -> None:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return
        version = session.get(DocumentVersion, job.document_version_id)
        if version is None:
            return
        version.extraction_status = "needs_ocr"
        job.status = "needs_ocr"
        job.error_code = result.error_code
        job.error_message = result.error_message
        _clear_lease(job)
        session.commit()


def _restore_extraction(
    text: str | None,
    serialized_locations: list[dict[str, object]] | None,
) -> ExtractionResult:
    if text is None or serialized_locations is None:
        raise ValueError("Persisted document extraction is incomplete.")
    locations = tuple(
        ExtractedLocation(
            text=str(location["text"]),
            page_number=_optional_int(location.get("page_number")),
            paragraph_number=_optional_int(location.get("paragraph_number")),
            heading=(
                location.get("heading")
                if isinstance(location.get("heading"), str)
                else None
            ),
            structural_metadata=(
                location.get("structural_metadata", {})
                if isinstance(location.get("structural_metadata", {}), dict)
                else {}
            ),
        )
        for location in serialized_locations
    )
    return ExtractionResult(text=text, locations=locations, status="complete")


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _persist_chunks(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    chunks: list[DocumentChunkData],
    embedding_model: str,
) -> list[uuid.UUID] | None:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return None
        version = session.get(DocumentVersion, job.document_version_id)
        if version is None:
            return None
        if version.embedding_model != embedding_model:
            for chunk in session.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_version_id == version.id)
                .with_for_update()
            ).all():
                chunk.embedding = None
            version.embedding_model = embedding_model
        existing = {
            chunk.ordinal: chunk
            for chunk in session.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_version_id == version.id)
                .with_for_update()
            ).all()
        }
        desired_ordinals = {chunk.ordinal for chunk in chunks}
        for chunk_data in chunks:
            chunk = existing.get(chunk_data.ordinal)
            if chunk is None:
                session.add(
                    DocumentChunk(
                        document_version_id=version.id,
                        ordinal=chunk_data.ordinal,
                        text=chunk_data.text,
                        page_number=chunk_data.page_number,
                        paragraph_number=chunk_data.paragraph_number,
                        heading=chunk_data.heading,
                        structural_metadata=chunk_data.structural_metadata,
                        token_count=chunk_data.token_count,
                    )
                )
                continue
            if chunk.text != chunk_data.text:
                chunk.embedding = None
            chunk.text = chunk_data.text
            chunk.page_number = chunk_data.page_number
            chunk.paragraph_number = chunk_data.paragraph_number
            chunk.heading = chunk_data.heading
            chunk.structural_metadata = chunk_data.structural_metadata
            chunk.token_count = chunk_data.token_count

        for ordinal, chunk in existing.items():
            if ordinal not in desired_ordinals:
                session.delete(chunk)
        version.embedding_status = "running"
        session.flush()
        chunk_ids = list(
            session.scalars(
                select(DocumentChunk.id)
                .where(DocumentChunk.document_version_id == version.id)
                .order_by(DocumentChunk.ordinal)
            ).all()
        )
        session.commit()
        return chunk_ids


def _embed_missing_chunks(
    session_factory: SessionFactory | sessionmaker[Session],
    chunk_ids: list[uuid.UUID],
    document_title: str,
    service: EmbeddingProvider,
    settings: Settings,
    *,
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> bool:
    for batch_start in range(0, len(chunk_ids), settings.DOCUMENT_EMBEDDING_BATCH_SIZE):
        batch_ids = chunk_ids[
            batch_start : batch_start + settings.DOCUMENT_EMBEDDING_BATCH_SIZE
        ]
        for chunk_id in batch_ids:
            with session_factory() as session:
                chunk = session.get(DocumentChunk, chunk_id)
                if chunk is None or chunk.embedding is not None:
                    continue
                chunk_text = chunk.text
            if not _renew_lease(
                session_factory,
                job_id,
                lease_token,
                settings.DOCUMENT_WORKER_LEASE_SECONDS,
                settings.DOCUMENT_WORKER_LEASE_RENEWAL_SECONDS,
            ):
                return False
            vector = service.embed_texts(
                [chunk_text],
                document_title=document_title,
            )[0]
            if not _persist_embedding(
                session_factory,
                job_id,
                lease_token,
                chunk_id,
                vector,
            ):
                return False
    return True


def _persist_embedding(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    chunk_id: uuid.UUID,
    vector: list[float],
) -> bool:
    if len(vector) != EMBEDDING_DIMENSIONS or not all(
        math.isfinite(value) for value in vector
    ):
        raise EmbeddingServiceError(
            "invalid_embedding_response",
            "The embedding provider returned an invalid vector.",
            retriable=False,
        )
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return False
        chunk = session.scalar(
            select(DocumentChunk)
            .where(DocumentChunk.id == chunk_id)
            .with_for_update()
        )
        if chunk is None:
            return False
        if chunk.embedding is None:
            chunk.embedding = vector
            session.commit()
        return True


def _finalize_version(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    embedding_model: str,
) -> bool:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return False
        version = session.get(DocumentVersion, job.document_version_id)
        if version is None or version.extraction_status != "complete":
            return False
        chunk_count = session.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_version_id == version.id
            )
        )
        missing_embeddings = session.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_version_id == version.id,
                DocumentChunk.embedding.is_(None),
            )
        )
        if not chunk_count or missing_embeddings:
            raise EmbeddingServiceError(
                "incomplete_embeddings",
                "Document embeddings are incomplete.",
                retriable=True,
            )

        document = session.scalar(select(Document).where(Document.id == version.document_id).with_for_update())
        if document is None or document.deleted_at is not None:
            return False
        version.embedding_status = "complete"
        session.flush([version])
        version.embedding_model = embedding_model
        version.embedding_dimensions = EMBEDDING_DIMENSIONS
        current = session.get(DocumentVersion, document.active_version_id) if document.active_version_id else None
        activate = current is None or version.version_number >= current.version_number
        if activate:
            document.active_version_id = version.id
        document.updated_at = datetime.now(UTC)
        job.status = "complete"
        job.error_code = None
        job.error_message = None
        _clear_lease(job)
        record_admin_audit(
            session,
            actor_user_id=None,
            action="document.version_activated" if activate else "document.version_completed",
            target_type="document",
            target_id=document.id,
            details={
                "document_version_id": str(version.id),
                "version_number": version.version_number,
                "ingestion_job_id": str(job.id),
                "embedding_model": embedding_model,
            },
        )
        session.commit()
        return True


def _renew_lease(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    lease_seconds: int,
    renewal_interval_seconds: int,
) -> bool:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return False
        now = datetime.now(UTC)
        renewal_threshold = now + timedelta(seconds=renewal_interval_seconds)
        lease_expires_at = job.lease_expires_at
        if lease_expires_at is not None and lease_expires_at.tzinfo is None:
            lease_expires_at = lease_expires_at.replace(tzinfo=UTC)
        if (
            lease_expires_at is None
            or lease_expires_at <= renewal_threshold
        ):
            job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        else:
            return True
        session.commit()
        return True


def _lock_owned_job(
    session: Session,
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> IngestionJob | None:
    return session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.id == job_id,
            IngestionJob.status == "running",
            IngestionJob.lease_token == lease_token,
        )
        .with_for_update()
    )


def _record_failure(
    session_factory: SessionFactory | sessionmaker[Session],
    job_id: uuid.UUID,
    lease_token: uuid.UUID,
    maximum_attempts: int,
    *,
    code: str,
    message: str,
    retriable: bool,
    stage: str,
) -> None:
    with session_factory() as session:
        job = _lock_owned_job(session, job_id, lease_token)
        if job is None:
            return
        version = session.get(DocumentVersion, job.document_version_id)
        if version is not None:
            if stage == "embedding":
                version.embedding_status = "failed"
            else:
                version.extraction_status = "failed"

        should_retry = retriable and job.attempt_count < maximum_attempts
        job.status = "pending" if should_retry else "failed"
        job.error_code = code
        job.error_message = message
        _clear_lease(job)
        session.commit()
        logger.warning(
            "Document ingestion job %s ended with category %s; retry=%s",
            job_id,
            code,
            should_retry,
        )


def _clear_lease(job: IngestionJob) -> None:
    job.claimed_at = None
    job.lease_expires_at = None
    job.lease_token = None


if __name__ == "__main__":
    run_worker_forever()
