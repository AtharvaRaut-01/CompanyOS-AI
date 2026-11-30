"""add per-user JWT session version"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c31a7e5b9d20"
down_revision: Union[str, Sequence[str], None] = "b91e7a4c2d60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "auth_version")
