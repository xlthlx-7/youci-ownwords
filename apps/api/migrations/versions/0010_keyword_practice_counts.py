"""Track keyword-based practice counts separately from mastery evidence."""

from alembic import op
import sqlalchemy as sa


revision = '0010_keyword_practice_counts'
down_revision = '0009_word_learning'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('practice_records', sa.Column('counts_toward_practice', sa.Boolean(),
                                                nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column('practice_records', 'counts_toward_practice')
