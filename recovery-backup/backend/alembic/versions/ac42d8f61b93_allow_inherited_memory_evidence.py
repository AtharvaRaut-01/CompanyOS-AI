"""allow supplied evidence inherited from conversation memory

Revision ID: ac42d8f61b93
Revises: f2a6c8d91e43
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ac42d8f61b93"
down_revision: Union[str, Sequence[str], None] = "f2a6c8d91e43"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_FLAGS_CONSTRAINT = "ck_message_evidence_dependency_flags"


def upgrade() -> None:
    op.drop_constraint(
        _FLAGS_CONSTRAINT,
        "message_evidence_dependencies",
        type_="check",
    )
    op.create_check_constraint(
        _FLAGS_CONSTRAINT,
        "message_evidence_dependencies",
        "was_cited = false OR was_supplied = true",
    )


def downgrade() -> None:
    connection = op.get_bind()
    has_memory_provenance = connection.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM message_evidence_dependencies "
            "WHERE was_supplied = true AND was_retrieved = false)"
        )
    )
    if has_memory_provenance:
        raise RuntimeError(
            "Cannot downgrade while conversation memory evidence dependencies exist."
        )

    op.drop_constraint(
        _FLAGS_CONSTRAINT,
        "message_evidence_dependencies",
        type_="check",
    )
    op.create_check_constraint(
        _FLAGS_CONSTRAINT,
        "message_evidence_dependencies",
        "(was_cited = false OR was_supplied = true) AND "
        "(was_supplied = false OR was_retrieved = true)",
    )
