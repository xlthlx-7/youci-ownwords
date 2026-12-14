"""Keep semantic consent separate from the account's text provider configuration."""

from alembic import op
import sqlalchemy as sa

revision = '0014_review_preferences'
down_revision = '0013_link_evidence'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'review_preferences',
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('owners.id'), primary_key=True),
        sa.Column('semantic_enabled', sa.Boolean(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table('review_preferences')
