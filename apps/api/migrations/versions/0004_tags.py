"""Independent expression tags shared across scene categories."""
from alembic import op
import sqlalchemy as sa

revision = '0004_tags'
down_revision = '0003_training'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('tags',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), nullable=False),
        sa.Column('name', sa.String(30), nullable=False),
        sa.Column('normalized_name', sa.String(60), nullable=False),
        sa.UniqueConstraint('owner_id', 'normalized_name'))
    op.create_table('expression_tags',
        sa.Column('expression_id', sa.String(36), sa.ForeignKey('expressions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('tag_id', sa.String(36), sa.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True))
    op.create_index('ix_expression_tags_tag_id', 'expression_tags', ['tag_id'])


def downgrade():
    op.drop_table('expression_tags')
    op.drop_table('tags')
