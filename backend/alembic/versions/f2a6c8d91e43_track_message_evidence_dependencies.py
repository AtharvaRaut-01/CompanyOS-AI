"""track document evidence used in grounded answers

Revision ID: f2a6c8d91e43
Revises: e7f3a9c2b114
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2a6c8d91e43"
down_revision: Union[str, Sequence[str], None] = "e7f3a9c2b114"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "message_evidence_dependencies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("was_retrieved", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("was_supplied", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("was_cited", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name="fk_message_evidence_message_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "(was_cited = false OR was_supplied = true) AND "
            "(was_supplied = false OR was_retrieved = true)",
            name="ck_message_evidence_dependency_flags",
        ),
        sa.UniqueConstraint(
            "message_id",
            "chunk_id",
            name="uq_message_evidence_dependencies_message_chunk",
        ),
    )
    op.create_index(
        "ix_message_evidence_document_id",
        "message_evidence_dependencies",
        ["document_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_message_evidence_document_id",
        table_name="message_evidence_dependencies",
    )
    op.drop_table("message_evidence_dependencies")
