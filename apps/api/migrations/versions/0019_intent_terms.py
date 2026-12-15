"""Record only explicitly confirmed short titles and aliases, without backfill."""

import sqlalchemy as sa
from alembic import op

revision = "0019_intent_terms"
down_revision = "0018_learning_groups"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "scene_intent_terms",
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("intent_id", sa.String(36), nullable=False),
        sa.Column("normalized_term", sa.Text(), nullable=False),
        sa.Column("raw_term", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("owner_id", "scene_id", "normalized_term"),
        sa.CheckConstraint("length(trim(normalized_term)) > 0"),
        sa.CheckConstraint("length(trim(raw_term)) > 0"),
        sa.CheckConstraint("kind IN ('title', 'alias')"),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id", "intent_id"],
            ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"],
        ),
    )
    keys = ["owner_id", "scene_id", "intent_id"]
    op.create_index(
        "ux_intent_term_title",
        "scene_intent_terms",
        keys,
        unique=True,
        sqlite_where=sa.text("kind = 'title'"),
    )
    op.create_index("ix_intent_term_lookup", "scene_intent_terms", keys)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM scene_intent_terms LIMIT 1")):
        raise RuntimeError("已有用户确认的意图名称，禁止直接降级")
    op.drop_table("scene_intent_terms")
