"""allow needs_ocr as an ingestion terminal state

Revision ID: b683f41892da
Revises: a47c9d2e31f0
Create Date: 2026-11-02 17:29:00

"""
from typing import Sequence, Union

from alembic import op


revision: str = "b683f41892da"
down_revision: Union[str, Sequence[str], None] = "a47c9d2e31f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_document_versions_extraction_status",
        "document_versions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_document_versions_extraction_status",
        "document_versions",
        "extraction_status IN ('pending', 'running', 'complete', 'failed', 'needs_ocr')",
    )
    op.drop_constraint("ck_ingestion_jobs_status", "ingestion_jobs", type_="check")
    op.create_check_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
        "status IN ('pending', 'running', 'complete', 'failed', 'needs_ocr')",
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE ingestion_jobs
        SET status = 'failed'
        WHERE status = 'needs_ocr'
        """
    )
    op.execute(
        """
        UPDATE document_versions
        SET extraction_status = 'failed'
        WHERE extraction_status = 'needs_ocr'
        """
    )
    op.drop_constraint("ck_ingestion_jobs_status", "ingestion_jobs", type_="check")
    op.create_check_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
        "status IN ('pending', 'running', 'complete', 'failed')",
    )
    op.drop_constraint(
        "ck_document_versions_extraction_status",
        "document_versions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_document_versions_extraction_status",
        "document_versions",
        "extraction_status IN ('pending', 'running', 'complete', 'failed')",
    )
