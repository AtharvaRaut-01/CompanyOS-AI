from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.database import Base


_JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")
_EMBEDDING_TYPE = Vector(768).with_variant(JSON(), "sqlite")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "visibility IN ('COMPANY', 'HR_ONLY', 'PRIVATE')",
            name="ck_documents_visibility",
        ),
        ForeignKeyConstraint(
            ["id", "active_version_id"],
            ["document_versions.document_id", "document_versions.id"],
            name="fk_documents_active_version_same_document",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        Index("ix_documents_owner_id", "owner_id"),
        Index("ix_documents_active_version_id", "active_version_id"),
        Index("ix_documents_visibility_deleted_at", "visibility", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="COMPANY",
        server_default="COMPANY",
    )
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )
    document_metadata: Mapped[dict[str, object]] = mapped_column(
        "metadata",
        _JSON_TYPE,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    owner: Mapped[User] = relationship(
        back_populates="owned_documents",
        foreign_keys=[owner_id],
    )
    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="document",
        foreign_keys="DocumentVersion.document_id",
        order_by="DocumentVersion.version_number",
    )
    active_version: Mapped[DocumentVersion | None] = relationship(
        primaryjoin=(
            "and_(Document.id == DocumentVersion.document_id, "
            "Document.active_version_id == DocumentVersion.id)"
        ),
        foreign_keys="[Document.active_version_id]",
        post_update=True,
    )
    read_grants: Mapped[list[DocumentReadGrant]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )
    management_grants: Mapped[list[DocumentManagementGrant]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_versions_document_version_number",
        ),
        UniqueConstraint(
            "document_id",
            "id",
            name="uq_document_versions_document_id_id",
        ),
        UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
        CheckConstraint(
            "version_number > 0",
            name="ck_document_versions_version_number_positive",
        ),
        CheckConstraint("file_size >= 0", name="ck_document_versions_file_size_nonnegative"),
        CheckConstraint(
            "extraction_status IN ('pending', 'running', 'complete', 'failed', 'needs_ocr')",
            name="ck_document_versions_extraction_status",
        ),
        CheckConstraint(
            "embedding_status IN ('pending', 'running', 'complete', 'failed')",
            name="ck_document_versions_embedding_status",
        ),
        CheckConstraint(
            "embedding_dimensions IS NULL OR embedding_dimensions = 768",
            name="ck_document_versions_embedding_dimensions",
        ),
        ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_versions_document_id_documents",
            ondelete="RESTRICT",
        ),
        Index("ix_document_versions_document_created_at", "document_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    extraction_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    embedding_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extractor_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_locations: Mapped[list[dict[str, object]] | None] = mapped_column(
        _JSON_TYPE,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    document: Mapped[Document] = relationship(
        back_populates="versions",
        foreign_keys=[document_id],
    )
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.ordinal",
    )
    ingestion_job: Mapped[IngestionJob | None] = relationship(
        back_populates="document_version",
        cascade="all, delete-orphan",
        uselist=False,
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_version_id", "id", name="uq_document_chunks_version_id"),
        UniqueConstraint(
            "document_version_id",
            "ordinal",
            name="uq_document_chunks_version_ordinal",
        ),
        CheckConstraint("ordinal >= 0", name="ck_document_chunks_ordinal_nonnegative"),
        CheckConstraint(
            "token_count IS NULL OR token_count >= 0",
            name="ck_document_chunks_token_count_nonnegative",
        ),
        ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_document_chunks_document_version_id",
            ondelete="CASCADE",
        ),
        Index("ix_document_chunks_document_version_id", "document_version_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paragraph_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    heading: Mapped[str | None] = mapped_column(String(512), nullable=True)
    structural_metadata: Mapped[dict[str, object]] = mapped_column(
        _JSON_TYPE,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'"),
    )
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(_EMBEDDING_TYPE, nullable=True)

    version: Mapped[DocumentVersion] = relationship(back_populates="chunks")


class DocumentReadGrant(Base):
    __tablename__ = "document_read_grants"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "user_id",
            name="uq_document_read_grants_document_user",
        ),
        ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_read_grants_document_id",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_document_read_grants_user_id",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name="fk_document_read_grants_granted_by_user_id",
            ondelete="RESTRICT",
        ),
        Index("ix_document_read_grants_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    document: Mapped[Document] = relationship(back_populates="read_grants")
    user: Mapped[User] = relationship(
        back_populates="document_read_grants",
        foreign_keys=[user_id],
    )
    granted_by: Mapped[User] = relationship(
        back_populates="document_read_grants_issued",
        foreign_keys=[granted_by_user_id],
    )


class DocumentManagementGrant(Base):
    __tablename__ = "document_management_grants"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "user_id",
            name="uq_document_management_grants_document_user",
        ),
        ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_management_grants_document_id",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_document_management_grants_user_id",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name="fk_document_management_grants_granted_by_user_id",
            ondelete="RESTRICT",
        ),
        Index("ix_document_management_grants_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    document: Mapped[Document] = relationship(back_populates="management_grants")
    user: Mapped[User] = relationship(
        back_populates="document_management_grants",
        foreign_keys=[user_id],
    )
    granted_by: Mapped[User] = relationship(
        back_populates="document_management_grants_issued",
        foreign_keys=[granted_by_user_id],
    )


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id",
            name="uq_ingestion_jobs_document_version",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'complete', 'failed', 'needs_ocr')",
            name="ck_ingestion_jobs_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_ingestion_jobs_attempt_count_nonnegative",
        ),
        ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_ingestion_jobs_document_version_id",
            ondelete="CASCADE",
        ),
        Index("ix_ingestion_jobs_status_lease_expires_at", "status", "lease_expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    document_version: Mapped[DocumentVersion] = relationship(
        back_populates="ingestion_job",
    )
