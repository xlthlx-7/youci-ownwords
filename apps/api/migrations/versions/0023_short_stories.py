"""Keep recommendations separate from confirmed uses and learning consent."""

import sqlalchemy as sa
from alembic import op

revision = "0023_short_stories"
down_revision = "0022_scene_notes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("expressions", sa.Column("optional_chunks", sa.JSON(), nullable=True))
    op.create_table(
        "paragraph_preferences",
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("owners.id"), primary_key=True),
        sa.Column(
            "max_sentences", sa.Integer(), sa.CheckConstraint("max_sentences BETWEEN 1 AND 5"), nullable=False
        ),
        sa.Column(
            "difficulty", sa.Integer(), sa.CheckConstraint("difficulty BETWEEN 1 AND 3"), nullable=False
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
    )
    op.create_table(
        "story_rounds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("owners.id"), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=True),
        sa.Column("recording_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("story_rounds")
    op.drop_table("paragraph_preferences")
    op.drop_column("expressions", "optional_chunks")
