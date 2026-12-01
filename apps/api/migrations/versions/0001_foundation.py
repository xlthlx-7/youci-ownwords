"""Initial owner, expression, associations, audio and durable jobs."""
from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('owners', sa.Column('id', sa.String(36), primary_key=True), sa.Column('name', sa.String(80), nullable=False))
    op.bulk_insert(sa.table('owners', sa.column('id', sa.String), sa.column('name', sa.String)), [{'id': 'local-owner', 'name': '本地学习者'}])
    for table, value, normalized, length in [('scenes', 'name', 'normalized_name', 40), ('words', 'text', 'normalized_text', 80)]:
        op.create_table(table,
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
            sa.Column(value, sa.String(length), nullable=False),
            sa.Column(normalized, sa.String(length * 2), nullable=False),
            sa.UniqueConstraint('owner_id', normalized))
    op.create_table('expressions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('client_request_id', sa.String(80), nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('title', sa.String(120), nullable=False), sa.Column('source', sa.String(12), nullable=False),
        sa.Column('task', sa.String(300), nullable=False), sa.Column('original_text', sa.Text, nullable=False),
        sa.Column('revision', sa.Integer, nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'client_request_id'))
    op.create_index('ix_expressions_owner_id', 'expressions', ['owner_id'])
    for table, target in [('expression_scenes', 'scenes'), ('expression_words', 'words')]:
        op.create_table(table,
            sa.Column('expression_id', sa.String(36), sa.ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('scene_id' if target == 'scenes' else 'word_id', sa.String(36), sa.ForeignKey(target + '.id', ondelete='CASCADE'), primary_key=True))
    op.create_table('sentences', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('expression_id', sa.String(36), sa.ForeignKey('expressions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('position', sa.Integer, nullable=False), sa.Column('en', sa.Text, nullable=False), sa.Column('zh', sa.Text, nullable=False))
    op.create_index('ix_sentences_expression_id', 'sentences', ['expression_id'])
    op.create_table('audio_assets', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('filename', sa.String(100), nullable=False), sa.Column('storage_key', sa.String(100), unique=True, nullable=False),
        sa.Column('mime_type', sa.String(80), nullable=False), sa.Column('size_bytes', sa.Integer, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_audio_assets_owner_id', 'audio_assets', ['owner_id'])
    op.create_table('jobs', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False), sa.Column('audio_id', sa.String(36), sa.ForeignKey('audio_assets.id'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('result_text', sa.Text, nullable=False),
        sa.Column('error_code', sa.String(50), nullable=False), sa.Column('error_message', sa.String(300), nullable=False),
        sa.Column('elapsed_ms', sa.Integer), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True)), sa.Column('completed_at', sa.DateTime(timezone=True)))
    op.create_index('ix_jobs_owner_id', 'jobs', ['owner_id'])
    op.create_index('ix_jobs_status', 'jobs', ['status'])

def downgrade():
    for table in ['jobs', 'audio_assets', 'sentences', 'expression_words', 'expression_scenes', 'expressions', 'words', 'scenes', 'owners']:
        op.drop_table(table)
