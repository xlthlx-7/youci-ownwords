"""Indexes for expression pages, reverse word links and existing practice lookups."""
from alembic import op

revision = '0012_library_indexes'
down_revision = '0011_scene_chunk_links'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_expression_words_word_expression', 'expression_words', ['word_id', 'expression_id'])
    op.create_index('ix_expressions_library_order', 'expressions', ['owner_id', 'deleted_at', 'updated_at', 'id'])
    op.create_index('ix_practice_records_unit_eligible', 'practice_records', ['unit_id', 'eligible'])


def downgrade():
    op.drop_index('ix_practice_records_unit_eligible', table_name='practice_records')
    op.drop_index('ix_expressions_library_order', table_name='expressions')
    op.drop_index('ix_expression_words_word_expression', table_name='expression_words')
