"""Bind evidence to a single use and reuse existing training media."""

from alembic import op
import sqlalchemy as sa

revision = '0013_link_evidence'
down_revision = '0012_library_indexes'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        'ux_link_example_ref', 'link_examples', ['owner_id', 'link_id', 'id', 'unit_id'], unique=True
    )
    op.add_column(
        'training_attempts',
        sa.Column(
            'practice_scope',
            sa.String(length=12),
            sa.CheckConstraint("practice_scope IN ('sentence','link')"),
            server_default='sentence',
            nullable=False,
        ),
    )
    op.create_index(
        'ux_attempt_media_scope',
        'training_attempts',
        ['owner_id', 'id', 'unit_id', 'practice_scope'],
        unique=True,
    )
    op.create_table(
        'sense_exposures',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('sense_id', sa.String(length=36), nullable=False),
        sa.Column('client_request_id', sa.String(length=100), nullable=False),
        sa.Column('source', sa.String(length=32), nullable=False),
        sa.Column('shown_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('study_day', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id', 'sense_id'],
            ['chunk_senses.owner_id', 'chunk_senses.id'],
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'client_request_id', 'sense_id'),
    )
    op.create_index(
        'ix_sense_day', 'sense_exposures', ['owner_id', 'sense_id', 'study_day', 'shown_at'], unique=False
    )
    op.create_table(
        'link_practices',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('example_id', sa.String(length=36), nullable=False),
        sa.Column('unit_id', sa.String(length=36), nullable=False),
        sa.Column('practice_scope', sa.String(length=12), nullable=False),
        sa.Column('attempt_id', sa.String(length=36), nullable=True),
        sa.Column('client_request_id', sa.String(length=80), nullable=False),
        sa.Column('mode', sa.String(length=12), nullable=False),
        sa.Column('practice_kind', sa.String(length=16), nullable=False),
        sa.Column('prompt_snapshot', sa.JSON(), nullable=False),
        sa.Column('content_version', sa.String(length=64), nullable=False),
        sa.Column('hint_flags', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('answer_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('study_day', sa.Date(), nullable=True),
        sa.CheckConstraint("practice_scope='link' AND mode IN ('recall','guided','free')"),
        sa.CheckConstraint('(answer_at IS NULL) = (study_day IS NULL)'),
        sa.ForeignKeyConstraint(
            ['owner_id', 'attempt_id', 'unit_id', 'practice_scope'],
            [
                'training_attempts.owner_id',
                'training_attempts.id',
                'training_attempts.unit_id',
                'training_attempts.practice_scope',
            ],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'example_id', 'unit_id'],
            ['link_examples.owner_id', 'link_examples.link_id', 'link_examples.id', 'link_examples.unit_id'],
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('attempt_id'),
        sa.UniqueConstraint('owner_id', 'client_request_id'),
        sa.UniqueConstraint('owner_id', 'link_id', 'id'),
    )
    op.create_index(
        'ix_link_answers', 'link_practices', ['owner_id', 'link_id', 'study_day', 'answer_at'], unique=False
    )
    op.create_table(
        'link_questions',
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('example_id', sa.String(length=36), nullable=False),
        sa.Column('content_version', sa.String(length=64), nullable=False),
        sa.Column('prompt_version', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.String(length=36), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'example_id', 'unit_id'],
            ['link_examples.owner_id', 'link_examples.link_id', 'link_examples.id', 'link_examples.unit_id'],
        ),
        sa.PrimaryKeyConstraint('owner_id', 'link_id', 'example_id', 'content_version', 'prompt_version'),
    )
    op.create_table(
        'link_assessments',
        sa.Column('practice_id', sa.String(length=36), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('meaning_result', sa.String(length=32), nullable=False),
        sa.Column('chunk_result', sa.String(length=32), nullable=False),
        sa.Column('evidence_source', sa.String(length=32), nullable=False),
        sa.Column('outcome', sa.String(length=32), nullable=False),
        sa.Column('evidence', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('version > 0'),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'practice_id'],
            ['link_practices.owner_id', 'link_practices.link_id', 'link_practices.id'],
        ),
        sa.PrimaryKeyConstraint('practice_id', 'version'),
        sa.UniqueConstraint('owner_id', 'link_id', 'practice_id', 'version'),
    )
    op.create_table(
        'link_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('practice_id', sa.String(length=36), nullable=True),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('client_request_id', sa.String(length=80), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'practice_id'],
            ['link_practices.owner_id', 'link_practices.link_id', 'link_practices.id'],
        ),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id'],
            ['scene_chunk_links.owner_id', 'scene_chunk_links.id'],
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'kind', 'client_request_id'),
    )
    op.create_index('ix_link_event_time', 'link_events', ['owner_id', 'link_id', 'created_at'], unique=False)
    op.create_table(
        'link_daily_results',
        sa.Column('owner_id', sa.String(length=36), nullable=False),
        sa.Column('link_id', sa.String(length=36), nullable=False),
        sa.Column('study_day', sa.Date(), nullable=False),
        sa.Column('practice_id', sa.String(length=36), nullable=False),
        sa.Column('assessment_version', sa.Integer(), nullable=False),
        sa.Column('policy_version', sa.Integer(), nullable=False),
        sa.Column('before', sa.JSON(), nullable=False),
        sa.Column('after', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ['owner_id', 'link_id', 'practice_id', 'assessment_version'],
            [
                'link_assessments.owner_id',
                'link_assessments.link_id',
                'link_assessments.practice_id',
                'link_assessments.version',
            ],
        ),
        sa.PrimaryKeyConstraint('owner_id', 'link_id', 'study_day'),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM training_attempts WHERE practice_scope='link' LIMIT 1")):
        raise RuntimeError(
            'Cannot downgrade linked audio into sentence attempts. Restore the pre-upgrade backup.'
        )
    op.drop_table('link_daily_results')
    op.drop_index('ix_link_event_time', table_name='link_events')
    op.drop_table('link_events')
    op.drop_table('link_assessments')
    op.drop_table('link_questions')
    op.drop_index('ix_link_answers', table_name='link_practices')
    op.drop_table('link_practices')
    op.drop_index('ix_sense_day', table_name='sense_exposures')
    op.drop_table('sense_exposures')
    op.drop_index('ux_attempt_media_scope', table_name='training_attempts')
    op.drop_column('training_attempts', 'practice_scope')
    op.drop_index('ux_link_example_ref', table_name='link_examples')
