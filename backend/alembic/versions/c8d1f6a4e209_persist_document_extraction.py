"""persist extracted text and source locations per document version

Revision ID: c8d1f6a4e209
Revises: b683f41892da
Create Date: 2026-11-02 18:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c8d1f6a4e209"
down_revision: Union[str, Sequence[str], None] = "b683f41892da"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "document_versions",
        sa.Column("extracted_text", sa.Text(), nullable=True),
    )
    op.add_column(
        "document_versions",
        sa.Column(
            "extraction_locations",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("document_versions", "extraction_locations")
    op.drop_column("document_versions", "extracted_text")
