"""Stage/unit attempts, progress and evaluation jobs."""
from alembic import op
import sqlalchemy as sa

revision = '0003_training'
down_revision = '0002_ai_materials'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('training_units',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('expression_id', sa.String(36), sa.ForeignKey('expressions.id'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False), sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=False), sa.Column('sentence_ids', sa.JSON(), nullable=False),
        sa.Column('en', sa.Text(), nullable=False), sa.Column('zh', sa.Text(), nullable=False),
        sa.Column('cues', sa.JSON(), nullable=False), sa.Column('active', sa.Boolean(), nullable=False),
        sa.UniqueConstraint('expression_id','kind','content_hash'))
    op.create_index('ix_training_units_owner_id','training_units',['owner_id'])
    op.create_index('ix_training_units_expression_id','training_units',['expression_id'])
    op.create_table('training_attempts',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('owner_id',sa.String(36),sa.ForeignKey('owners.id'),nullable=False),
        sa.Column('client_request_id',sa.String(80),nullable=False),
        sa.Column('unit_id',sa.String(36),sa.ForeignKey('training_units.id'),nullable=False),
        sa.Column('stage',sa.Integer(),nullable=False), sa.Column('focus',sa.String(12),nullable=False),
        sa.Column('target',sa.String(80),nullable=False), sa.Column('status',sa.String(24),nullable=False),
        sa.Column('hint_events',sa.JSON(),nullable=False),
        sa.Column('transcription_job_id',sa.String(36),nullable=True),
        sa.Column('evaluation_job_id',sa.String(36),nullable=True),
        sa.Column('raw_transcript',sa.Text(),nullable=False), sa.Column('answer_text',sa.Text(),nullable=False),
        sa.Column('feedback',sa.JSON(),nullable=True), sa.Column('mastery',sa.String(30),nullable=True),
        sa.Column('drills',sa.JSON(),nullable=False), sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('completed_at',sa.DateTime(timezone=True),nullable=True),
        sa.UniqueConstraint('owner_id','client_request_id'))
    op.create_index('ix_training_attempts_owner_id','training_attempts',['owner_id'])
    op.create_index('ix_training_attempts_unit_id','training_attempts',['unit_id'])
    op.create_table('training_progress',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('unit_id',sa.String(36),sa.ForeignKey('training_units.id'),nullable=False),
        sa.Column('stage',sa.Integer(),nullable=False),sa.Column('focus',sa.String(12),nullable=False),
        sa.Column('target',sa.String(80),nullable=False),sa.Column('mastery',sa.String(30),nullable=False),
        sa.Column('latest_attempt_id',sa.String(36),sa.ForeignKey('training_attempts.id'),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('unit_id','stage','focus','target'))
    op.create_index('ix_training_progress_unit_id','training_progress',['unit_id'])
    with op.batch_alter_table('jobs') as batch:
        batch.alter_column('audio_id',existing_type=sa.String(36),nullable=True)
        batch.add_column(sa.Column('attempt_id',sa.String(36),nullable=True))
        batch.add_column(sa.Column('client_request_id',sa.String(80),nullable=True))
        batch.add_column(sa.Column('result_json',sa.JSON(),nullable=True))
        batch.create_foreign_key('fk_jobs_attempt','training_attempts',['attempt_id'],['id'])
        batch.create_unique_constraint('uq_jobs_owner_client',['owner_id','client_request_id'])


def downgrade():
    raise RuntimeError('Training history is persistent; restore a verified backup to roll back this migration.')
