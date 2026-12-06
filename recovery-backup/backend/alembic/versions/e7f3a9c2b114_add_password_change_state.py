"""add password change state and make verification opt-in

Revision ID: e7f3a9c2b114
Revises: d4c2b8f91a10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7f3a9c2b114"
down_revision: Union[str, Sequence[str], None] = "d4c2b8f91a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Existing verification values are intentionally untouched. Only future
    # inserts must default to unverified unless the provisioning workflow opts in.
    op.alter_column(
        "users",
        "is_verified",
        existing_type=sa.Boolean(),
        server_default=sa.false(),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "users",
        "is_verified",
        existing_type=sa.Boolean(),
        server_default=sa.true(),
        existing_nullable=False,
    )
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "must_change_password")
