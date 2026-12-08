"""Retain word progress when its supporting expression is removed."""

from alembic import op
import sqlalchemy as sa


revision = '0009_word_learning'
down_revision = '0008_accounts'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('expressions', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('words', sa.Column('learning_started_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('words', sa.Column('learned_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('words', sa.Column('mastered', sa.Boolean(), nullable=False, server_default='0'))
    op.execute('''UPDATE words SET learning_started_at = (
        SELECT min(expressions.created_at) FROM expressions
        JOIN expression_words ON expression_words.expression_id = expressions.id
        WHERE expression_words.word_id = words.id AND expressions.owner_id = words.owner_id
    )''')


def downgrade():
    op.drop_column('words', 'mastered')
    op.drop_column('words', 'learned_at')
    op.drop_column('words', 'learning_started_at')
    op.drop_column('expressions', 'deleted_at')
