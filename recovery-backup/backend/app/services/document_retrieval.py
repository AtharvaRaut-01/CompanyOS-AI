from __future__ import annotations

import uuid
from app.middleware.performance import stage, record_retrieved_count, metrics_var
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.models import Document, DocumentChunk, DocumentVersion, User
from app.config import get_settings
from app.services.document_access import readable_document_predicate
from app.services.embedding_service import (
    EMBEDDING_DIMENSIONS,
    EmbeddingServiceError,
    GeminiEmbeddingService,
)


DEFAULT_TOP_K = 5
MAX_TOP_K = 100


@dataclass(frozen=True)
class RetrievalSource:
    document_id: uuid.UUID
    document_title: str
    original_filename: str
    document_version_id: uuid.UUID
    version_number: int
    chunk_id: uuid.UUID
    chunk_ordinal: int
    page_number: int | None
    paragraph_number: int | None
    heading: str | None
    structural_metadata: dict[str, object]


@dataclass(frozen=True)
class RetrievalResult:
    text: str
    cosine_distance: float
    source: RetrievalSource


def _retrieval_conditions(
    user: User,
    embedding_model: str,
) -> tuple[ColumnElement[bool], ...]:
    return (
        readable_document_predicate(user),
        Document.deleted_at.is_(None),
        Document.active_version_id == DocumentVersion.id,
        DocumentVersion.extraction_status == "complete",
        DocumentVersion.embedding_status == "complete",
        DocumentVersion.embedding_model == embedding_model,
        DocumentVersion.embedding_dimensions == EMBEDDING_DIMENSIONS,
        DocumentChunk.embedding.is_not(None),
    )


def _build_retrieval_statement(
    user: User,
    query_embedding: list[float],
    top_k: int,
    embedding_model: str,
):
    cosine_distance = DocumentChunk.embedding.cosine_distance(query_embedding)
    return (
        select(
            DocumentChunk.id.label("chunk_id"),
            DocumentChunk.text.label("chunk_text"),
            DocumentChunk.ordinal.label("chunk_ordinal"),
            DocumentChunk.page_number.label("page_number"),
            DocumentChunk.paragraph_number.label("paragraph_number"),
            DocumentChunk.heading.label("heading"),
            DocumentChunk.structural_metadata.label("structural_metadata"),
            Document.id.label("document_id"),
            Document.title.label("document_title"),
            Document.original_filename.label("original_filename"),
            DocumentVersion.id.label("document_version_id"),
            DocumentVersion.version_number.label("version_number"),
            cosine_distance.label("cosine_distance"),
        )
        .join(
            DocumentVersion,
            DocumentChunk.document_version_id == DocumentVersion.id,
        )
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(*_retrieval_conditions(user, embedding_model))
        .order_by(cosine_distance.asc(), DocumentChunk.id.asc())
        .limit(top_k)
    )


class DocumentRetrievalService:
    def __init__(
        self,
        embedding_service: GeminiEmbeddingService | None = None,
        *,
        top_k: int = DEFAULT_TOP_K,
        embedding_model: str | None = None,
    ) -> None:
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise TypeError("top_k must be an integer.")
        if not 1 <= top_k <= MAX_TOP_K:
            raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}.")

        self.embedding_service = (
            embedding_service
            if embedding_service is not None
            else GeminiEmbeddingService()
        )
        self.top_k = top_k
        service_settings = getattr(self.embedding_service, "settings", None)
        self.embedding_model = embedding_model or (
            service_settings.GEMINI_EMBEDDING_MODEL
            if service_settings is not None
            else get_settings().GEMINI_EMBEDDING_MODEL
        )

    def retrieve(
        self,
        session: Session,
        *,
        query: str,
        user: User,
    ) -> list[RetrievalResult]:
        if not query.strip():
            raise ValueError("query must not be empty.")
        metrics = metrics_var.get()
        if metrics is not None:
            metrics.retrieval_config = dict(strategy='authorized_exact_cosine_v1', top_k=self.top_k,
                embedding_model=self.embedding_model, dimensions=768, distance_cutoff=None)

        with stage('query_embedding', 'grounded'):
            embeddings = self.embedding_service.embed_texts(
                [query],
                document_title="",
            )
        if len(embeddings) != 1:
            raise EmbeddingServiceError(
                "invalid_embedding_response",
                "The embedding provider returned an invalid response.",
                retriable=False,
            )
        query_embedding = embeddings[0]
        if len(query_embedding) != EMBEDDING_DIMENSIONS:
            raise EmbeddingServiceError(
                "invalid_embedding_dimensions",
                "The embedding provider returned an unexpected vector dimension.",
                retriable=False,
            )

        with stage('vector_retrieval', 'grounded'):
            statement = _build_retrieval_statement(
                user,
                query_embedding,
                self.top_k,
                self.embedding_model,
            )
            rows = session.execute(statement).mappings().all()
            record_retrieved_count(len(rows))
        return [
            RetrievalResult(
                text=row["chunk_text"],
                cosine_distance=float(row["cosine_distance"]),
                source=RetrievalSource(
                    document_id=row["document_id"],
                    document_title=row["document_title"],
                    original_filename=row["original_filename"],
                    document_version_id=row["document_version_id"],
                    version_number=row["version_number"],
                    chunk_id=row["chunk_id"],
                    chunk_ordinal=row["chunk_ordinal"],
                    page_number=row["page_number"],
                    paragraph_number=row["paragraph_number"],
                    heading=row["heading"],
                    structural_metadata=row["structural_metadata"],
                ),
            )
            for row in rows
        ]
