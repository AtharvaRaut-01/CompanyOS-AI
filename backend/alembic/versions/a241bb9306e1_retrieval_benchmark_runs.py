"""Store versioned synthetic retrieval benchmark summaries."""
from alembic import op
import sqlalchemy as sa
revision = 'a241bb9306e1'
down_revision = 'e912ab034512'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('retrieval_benchmark_runs',
        sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('fingerprint', sa.String(64), nullable=False, unique=True),
        sa.Column('strategy', sa.String(80), nullable=False), sa.Column('artifact_version', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False), sa.Column('hardware', sa.JSON(), nullable=False),
        sa.Column('methodology', sa.JSON(), nullable=False), sa.Column('embedding_model', sa.String(128)),
        sa.Column('dimensions', sa.Integer()), sa.Column('top_k', sa.Integer()), sa.Column('workload', sa.String(128)),
        sa.Column('authorization_policy', sa.String(128)), sa.Column('dataset', sa.JSON()))
    op.create_index('ix_retrieval_benchmark_runs_timestamp', 'retrieval_benchmark_runs', ['timestamp'])
    op.create_table('retrieval_benchmark_observations',
        sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('run_id', sa.Uuid(), sa.ForeignKey('retrieval_benchmark_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('corpus_size', sa.Integer(), nullable=False), sa.Column('role', sa.String(16), nullable=False),
        sa.Column('warmup', sa.Integer(), nullable=False), sa.Column('iterations', sa.Integer(), nullable=False),
        sa.Column('mean_ms', sa.Float(), nullable=False), sa.Column('p50_ms', sa.Float(), nullable=False), sa.Column('p95_ms', sa.Float(), nullable=False),
        sa.UniqueConstraint('run_id', 'corpus_size', 'role'))
    op.create_index('ix_retrieval_benchmark_observations_run_id', 'retrieval_benchmark_observations', ['run_id'])


def downgrade():
    op.drop_table('retrieval_benchmark_observations')
    op.drop_table('retrieval_benchmark_runs')
