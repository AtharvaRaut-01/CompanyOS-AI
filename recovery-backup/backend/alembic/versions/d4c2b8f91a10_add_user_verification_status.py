"""add user verification status

Revision ID: d4c2b8f91a10
Revises: c8d1f6a4e209
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4c2b8f91a10"
down_revision: Union[str, Sequence[str], None] = "c8d1f6a4e209"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_verified")
