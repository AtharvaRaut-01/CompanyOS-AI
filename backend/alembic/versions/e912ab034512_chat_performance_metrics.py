"""Privacy-safe chat metrics."""
from alembic import op
import sqlalchemy as sa
revision = 'e912ab034512'
down_revision = 'c31a7e5b9d20'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('chat_performance_metrics',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('mode', sa.String(16), nullable=False),
        sa.Column('status_code', sa.Integer(), nullable=False),
        sa.Column('outcome', sa.String(16), nullable=False),
        sa.Column('model', sa.String(128)),
        sa.Column('retrieved_chunks', sa.Integer()), sa.Column('supplied_chunks', sa.Integer()),
        sa.Column('retrieval_config', sa.JSON()), sa.Column('stages', sa.JSON(), nullable=False))
    op.create_index('ix_chat_performance_metrics_created_at', 'chat_performance_metrics', ['created_at'])


def downgrade():
    op.drop_table('chat_performance_metrics')
