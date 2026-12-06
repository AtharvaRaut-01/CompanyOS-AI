"""Shared transaction-scoped checks for retrieval evidence."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Document, DocumentChunk, DocumentVersion, User
from app.services.document_access import readable_document_predicate
from app.services.document_retrieval import _retrieval_conditions
from app.services.retrieval_contracts import RetrievedEvidence


class RetrievalAuthorizationError(Exception):
    """The user or an evidence dependency is no longer eligible."""


def current_retrieval_user(session: Session, user_id: UUID) -> User:
    user = session.scalar(
        select(User).options(selectinload(User.role))
        .where(User.id == user_id, User.is_active.is_(True), User.is_verified.is_(True))
        .with_for_update().execution_options(populate_existing=True)
    )
    if user is None or user.must_change_password:
        raise RetrievalAuthorizationError("Benchmark user access changed")
    return user


def revalidate_sources(session: Session, user: User, candidates: tuple[RetrievedEvidence, ...],
                       *, embedding_model: str | None) -> None:
    expected = {
        (p.source.document_id, p.source.document_version_id, p.source.chunk_id)
        for candidate in candidates for p in candidate.passages
    }
    if not expected:
        return
    conditions = _retrieval_conditions(user, embedding_model) if embedding_model is not None else (
        readable_document_predicate(user), Document.deleted_at.is_(None),
        Document.active_version_id == DocumentVersion.id,
        DocumentVersion.extraction_status == "complete", DocumentVersion.embedding_status == "complete",
    )
    actual = set(session.execute(
        select(Document.id, DocumentVersion.id, DocumentChunk.id)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .join(DocumentChunk, DocumentChunk.document_version_id == DocumentVersion.id)
        .where(DocumentChunk.id.in_({chunk for _, _, chunk in expected}), *conditions)
        .order_by(Document.id).with_for_update(of=(Document, DocumentVersion, DocumentChunk))
    ).all())
    if not expected.issubset(actual):
        raise RetrievalAuthorizationError("Benchmark source access changed")
