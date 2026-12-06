"""add document models for RAG

Revision ID: a47c9d2e31f0
Revises: 1f0a2ce7a4b1
Create Date: 2026-11-03 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql


revision: str = "a47c9d2e31f0"
down_revision: Union[str, Sequence[str], None] = "1f0a2ce7a4b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.add_column(
        "messages",
        sa.Column(
            "answer_mode",
            sa.String(length=32),
            server_default="general",
            nullable=False,
        ),
    )
    op.add_column(
        "messages",
        sa.Column(
            "citations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_messages_answer_mode",
        "messages",
        "answer_mode IN ('general', 'grounded', 'insufficient_evidence')",
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column(
            "visibility",
            sa.String(length=20),
            server_default="COMPANY",
            nullable=False,
        ),
        sa.Column("active_version_id", sa.Uuid(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "visibility IN ('COMPANY', 'HR_ONLY', 'PRIVATE')",
            name="ck_documents_visibility",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_documents_owner_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_documents_owner_id", "documents", ["owner_id"])
    op.create_index(
        "ix_documents_active_version_id",
        "documents",
        ["active_version_id"],
    )
    op.create_index(
        "ix_documents_visibility_deleted_at",
        "documents",
        ["visibility", "deleted_at"],
    )

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column(
            "extraction_status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "embedding_status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("embedding_model", sa.String(length=100), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column("extractor_version", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_number > 0",
            name="ck_document_versions_version_number_positive",
        ),
        sa.CheckConstraint(
            "file_size >= 0",
            name="ck_document_versions_file_size_nonnegative",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('pending', 'running', 'complete', 'failed')",
            name="ck_document_versions_extraction_status",
        ),
        sa.CheckConstraint(
            "embedding_status IN ('pending', 'running', 'complete', 'failed')",
            name="ck_document_versions_embedding_status",
        ),
        sa.CheckConstraint(
            "embedding_dimensions IS NULL OR embedding_dimensions = 768",
            name="ck_document_versions_embedding_dimensions",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_versions_document_id_documents",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_versions_document_version_number",
        ),
        sa.UniqueConstraint(
            "document_id",
            "id",
            name="uq_document_versions_document_id_id",
        ),
        sa.UniqueConstraint("storage_key", name="uq_document_versions_storage_key"),
    )
    op.create_index(
        "ix_document_versions_document_created_at",
        "document_versions",
        ["document_id", "created_at"],
    )
    op.create_foreign_key(
        "fk_documents_active_version_same_document",
        "documents",
        "document_versions",
        ["id", "active_version_id"],
        ["document_id", "id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.execute(
        """
        CREATE FUNCTION companyos_check_active_document_version_ready()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            IF NEW.active_version_id IS NOT NULL AND NOT EXISTS (
                SELECT 1
                FROM document_versions
                WHERE id = NEW.active_version_id
                  AND document_id = NEW.id
                  AND extraction_status = 'complete'
                  AND embedding_status = 'complete'
            ) THEN
                RAISE EXCEPTION 'active document version must be fully ingested'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER documents_active_version_ready
        BEFORE INSERT OR UPDATE OF active_version_id ON documents
        FOR EACH ROW
        EXECUTE FUNCTION companyos_check_active_document_version_ready()
        """
    )
    op.execute(
        """
        CREATE FUNCTION companyos_prevent_active_version_status_regression()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            IF (
                NEW.extraction_status <> 'complete'
                OR NEW.embedding_status <> 'complete'
            ) AND EXISTS (
                SELECT 1
                FROM documents
                WHERE active_version_id = OLD.id
            ) THEN
                RAISE EXCEPTION 'active document version must remain fully ingested'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $function$
        """
    )
    op.execute(
        """
        CREATE TRIGGER document_versions_active_status_guard
        BEFORE UPDATE OF extraction_status, embedding_status ON document_versions
        FOR EACH ROW
        EXECUTE FUNCTION companyos_prevent_active_version_status_regression()
        """
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("paragraph_number", sa.Integer(), nullable=True),
        sa.Column("heading", sa.String(length=512), nullable=True),
        sa.Column(
            "structural_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("embedding", Vector(768), nullable=True),
        sa.CheckConstraint(
            "ordinal >= 0",
            name="ck_document_chunks_ordinal_nonnegative",
        ),
        sa.CheckConstraint(
            "token_count IS NULL OR token_count >= 0",
            name="ck_document_chunks_token_count_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_document_chunks_document_version_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_version_id",
            "ordinal",
            name="uq_document_chunks_version_ordinal",
        ),
    )
    op.create_index(
        "ix_document_chunks_document_version_id",
        "document_chunks",
        ["document_version_id"],
    )

    op.create_table(
        "document_read_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_read_grants_document_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_document_read_grants_user_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name="fk_document_read_grants_granted_by_user_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "user_id",
            name="uq_document_read_grants_document_user",
        ),
    )
    op.create_index(
        "ix_document_read_grants_user_id",
        "document_read_grants",
        ["user_id"],
    )

    op.create_table(
        "document_management_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_management_grants_document_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_document_management_grants_user_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name="fk_document_management_grants_granted_by_user_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "user_id",
            name="uq_document_management_grants_document_user",
        ),
    )
    op.create_index(
        "ix_document_management_grants_user_id",
        "document_management_grants",
        ["user_id"],
    )

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'complete', 'failed')",
            name="ck_ingestion_jobs_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_ingestion_jobs_attempt_count_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_ingestion_jobs_document_version_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_version_id",
            name="uq_ingestion_jobs_document_version",
        ),
    )
    op.create_index(
        "ix_ingestion_jobs_status_lease_expires_at",
        "ingestion_jobs",
        ["status", "lease_expires_at"],
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER document_versions_active_status_guard ON document_versions")
    op.execute("DROP FUNCTION companyos_prevent_active_version_status_regression()")
    op.execute("DROP TRIGGER documents_active_version_ready ON documents")
    op.execute("DROP FUNCTION companyos_check_active_document_version_ready()")
    op.drop_index(
        "ix_ingestion_jobs_status_lease_expires_at",
        table_name="ingestion_jobs",
    )
    op.drop_table("ingestion_jobs")
    op.drop_index(
        "ix_document_management_grants_user_id",
        table_name="document_management_grants",
    )
    op.drop_table("document_management_grants")
    op.drop_index("ix_document_read_grants_user_id", table_name="document_read_grants")
    op.drop_table("document_read_grants")
    op.drop_index(
        "ix_document_chunks_document_version_id",
        table_name="document_chunks",
    )
    op.drop_table("document_chunks")
    op.drop_constraint(
        "fk_documents_active_version_same_document",
        "documents",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_document_versions_document_created_at",
        table_name="document_versions",
    )
    op.drop_table("document_versions")
    op.drop_index("ix_documents_visibility_deleted_at", table_name="documents")
    op.drop_index("ix_documents_active_version_id", table_name="documents")
    op.drop_index("ix_documents_owner_id", table_name="documents")
    op.drop_table("documents")

    op.drop_constraint("ck_messages_answer_mode", "messages", type_="check")
    op.drop_column("messages", "citations")
    op.drop_column("messages", "answer_mode")
