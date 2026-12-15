"""Constrain an optional review scope to both the group and the intent's scene."""

import sqlalchemy as sa
from alembic import op

revision = "0020_intent_scope"
down_revision = "0019_intent_terms"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "review_groups", sa.Column("direct_only", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.create_index(
        "ux_review_group_exact_scene", "review_groups", ["owner_id", "scene_id", "id"], unique=True
    )
    op.create_table(
        "review_group_intent_scopes",
        sa.Column("group_id", sa.String(36), nullable=False, primary_key=True),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("scene_id", sa.String(36), nullable=False),
        sa.Column("intent_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id", "group_id"],
            ["review_groups.owner_id", "review_groups.scene_id", "review_groups.id"],
        ),
        sa.ForeignKeyConstraint(
            ["owner_id", "scene_id", "intent_id"],
            ["scene_intents.owner_id", "scene_intents.scene_id", "scene_intents.id"],
        ),
    )
    op.create_index(
        "ix_group_scope_intent", "review_group_intent_scopes", ["owner_id", "scene_id", "intent_id"]
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM review_group_intent_scopes LIMIT 1")):
        raise RuntimeError("仍有意图练习组，禁止直接降级")
    if op.get_bind().scalar(sa.text("SELECT 1 FROM review_groups WHERE direct_only=1 LIMIT 1")):
        raise RuntimeError("仍有直属场景组，禁止直接降级")
    op.drop_table("review_group_intent_scopes")
    op.drop_column("review_groups", "direct_only")
    op.drop_index("ux_review_group_exact_scene", table_name="review_groups")
