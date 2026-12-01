"""Store current-material learning cues and idempotent AI results."""
from alembic import op
import sqlalchemy as sa

revision = '0002_ai_materials'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('expressions', sa.Column('learning_support', sa.JSON(), nullable=True))
    op.create_table('ai_requests',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('client_request_id', sa.String(80), nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('operation', sa.String(20), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('error_code', sa.String(50), nullable=False),
        sa.Column('error_message', sa.String(300), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'client_request_id'))
    op.create_index('ix_ai_requests_owner_id', 'ai_requests', ['owner_id'])


def downgrade():
    op.drop_table('ai_requests')
    with op.batch_alter_table('expressions') as batch:
        batch.drop_column('learning_support')
